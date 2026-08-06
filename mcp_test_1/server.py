"""Servidor MCP mínimo: un bloc de notas en memoria.

Expone las tres primitivas del protocolo (tools, resources y prompts) sobre
transporte stdio, usando la API de bajo nivel del SDK (`mcp.server.Server`).

A diferencia de la capa de alto nivel, aquí nada es implícito: el JSON Schema
de cada herramienta se escribe a mano y el despacho por nombre también. A
cambio se ve exactamente qué viaja por el protocolo.
"""

import asyncio
import logging
import sys
from typing import Any
from urllib.parse import unquote

import mcp.types as types

# `Server` es la implementación de bajo nivel. En mcp 2.x los handlers no se
# registran con decoradores: se pasan al constructor como callbacks `on_*`.
from mcp.server import Server, ServerRequestContext
from mcp.server.stdio import stdio_server

# Regla nº 1 del README: en stdio, stdout pertenece al canal JSON-RPC. Todo log
# va a stderr; un print() corrompería el protocolo y tiraría la conexión.
logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("bloc-de-notas")

# El almacén: un dict título -> contenido, en memoria. Se pierde al cerrar el
# proceso. Sustituirlo por una BD real es el primer "siguiente paso" del README.
NOTAS: dict[str, str] = {}

# Longitud del extracto de `listar_notas`. Se recorta a propósito para no
# gastar ventana de contexto del modelo con notas largas.
EXTRACTO = 60

# Esquema del identificador de una nota. Se reutiliza en varias herramientas.
ESQUEMA_TITULO = {
    "type": "string",
    "description": "Título exacto de la nota.",
    "minLength": 1,
}


# ---------------------------------------------------------------------------
# Utilidades internas
# ---------------------------------------------------------------------------


def _normalizar_titulo(valor: Any) -> str:
    """Valida un título y lo devuelve limpio.

    Centraliza la regla nº 3 del README: validar siempre lo que llega, porque
    los parámetros los genera un modelo y no un formulario. En la API de bajo
    nivel esto es obligatorio — nadie valida los argumentos por nosotros.
    """
    if not isinstance(valor, str):
        raise ValueError("El título debe ser texto.")

    limpio = valor.strip()

    # Un título vacío haría la nota inaccesible: no habría forma de referirla.
    if not limpio:
        raise ValueError("El título no puede estar vacío.")

    return limpio


def _texto(mensaje: str) -> types.CallToolResult:
    """Envuelve un mensaje en el resultado que espera el protocolo."""
    return types.CallToolResult(content=[types.TextContent(type="text", text=mensaje)])


# ---------------------------------------------------------------------------
# Tools — las controla el modelo
# ---------------------------------------------------------------------------


async def on_list_tools(
    ctx: ServerRequestContext[Any],
    params: types.PaginatedRequestParams | None,
) -> types.ListToolsResult:
    """Responde a `tools/list`: el catálogo que el cliente muestra al modelo.

    Las descripciones de aquí son lo único, junto al esquema, que el modelo lee
    para decidir si una herramienta le sirve (regla nº 2: son prompts).
    """
    return types.ListToolsResult(
        tools=[
            types.Tool(
                name="crear_nota",
                description=(
                    "Guarda una nota de texto con un título. Si ya existe una "
                    "nota con ese mismo título, se sobrescribe su contenido. "
                    "Úsala cuando el usuario quiera apuntar, guardar o "
                    "recordar algo."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "titulo": ESQUEMA_TITULO,
                        "contenido": {
                            "type": "string",
                            "description": "Texto completo de la nota.",
                        },
                    },
                    "required": ["titulo", "contenido"],
                },
            ),
            types.Tool(
                name="listar_notas",
                description=(
                    "Lista todas las notas guardadas con un extracto de cada "
                    "una. Devuelve solo el principio del contenido; para leer "
                    "una nota completa usa el recurso notas://{titulo}."
                ),
                input_schema={"type": "object", "properties": {}},
            ),
            types.Tool(
                name="borrar_nota",
                description=(
                    "Elimina de forma permanente la nota con el título "
                    "indicado. Falla si no existe ninguna nota con ese título."
                ),
                input_schema={
                    "type": "object",
                    "properties": {"titulo": ESQUEMA_TITULO},
                    "required": ["titulo"],
                },
            ),
        ]
    )


def _crear_nota(argumentos: dict[str, Any]) -> str:
    titulo = _normalizar_titulo(argumentos.get("titulo"))
    contenido = argumentos.get("contenido")

    if not isinstance(contenido, str):
        raise ValueError("El contenido debe ser texto.")

    # Distinguimos alta de sobrescritura solo para devolver un mensaje honesto:
    # el modelo lo leerá y se lo contará al usuario.
    existia = titulo in NOTAS
    NOTAS[titulo] = contenido

    log.info("Nota %s: %r", "sobrescrita" if existia else "creada", titulo)

    return f"Nota '{titulo}' {'sobrescrita' if existia else 'creada'}."


def _listar_notas() -> str:
    # Caso vacío explícito: una lista vacía invitaría al modelo a improvisar.
    if not NOTAS:
        return "No hay notas guardadas."

    lineas = []
    for titulo, contenido in NOTAS.items():
        # El "..." avisa al modelo de que el texto sigue, para que pida el
        # recurso completo si lo necesita.
        extracto = contenido[:EXTRACTO].replace("\n", " ")
        if len(contenido) > EXTRACTO:
            extracto += "..."
        lineas.append(f"- {titulo}: {extracto}")

    return f"{len(NOTAS)} nota(s):\n" + "\n".join(lineas)


def _borrar_nota(argumentos: dict[str, Any]) -> str:
    titulo = _normalizar_titulo(argumentos.get("titulo"))

    if titulo not in NOTAS:
        # Regla nº 4: el error lista los títulos disponibles para que el modelo
        # pueda corregirse solo en el siguiente intento.
        disponibles = ", ".join(NOTAS) if NOTAS else "ninguna"
        raise ValueError(
            f"No existe la nota '{titulo}'. Notas disponibles: {disponibles}."
        )

    del NOTAS[titulo]
    log.info("Nota borrada: %r", titulo)

    return f"Nota '{titulo}' borrada."


async def on_call_tool(
    ctx: ServerRequestContext[Any],
    params: types.CallToolRequestParams,
) -> types.CallToolResult:
    """Responde a `tools/call`: despacha por nombre y ejecuta.

    En la API de bajo nivel el enrutado es explícito. Los fallos se devuelven
    con `is_error=True` en lugar de propagarse: así el modelo recibe el motivo
    como texto y puede reintentar, que es justo lo que busca la regla nº 4.
    """
    argumentos = params.arguments or {}

    try:
        if params.name == "crear_nota":
            return _texto(_crear_nota(argumentos))
        if params.name == "listar_notas":
            return _texto(_listar_notas())
        if params.name == "borrar_nota":
            return _texto(_borrar_nota(argumentos))

        raise ValueError(f"Herramienta desconocida: '{params.name}'.")
    except ValueError as exc:
        log.warning("Error en %s: %s", params.name, exc)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=str(exc))],
            is_error=True,
        )


# ---------------------------------------------------------------------------
# Resources — los controla el cliente
# ---------------------------------------------------------------------------

ESQUEMA_URI = "notas://{titulo}"


async def on_list_resources(
    ctx: ServerRequestContext[Any],
    params: types.PaginatedRequestParams | None,
) -> types.ListResourcesResult:
    """Responde a `resources/list`: una entrada concreta por nota existente."""
    return types.ListResourcesResult(
        resources=[
            types.Resource(
                name=titulo,
                uri=f"notas://{titulo}",
                description=f"Contenido completo de la nota '{titulo}'.",
                mime_type="text/plain",
            )
            for titulo in NOTAS
        ]
    )


async def on_list_resource_templates(
    ctx: ServerRequestContext[Any],
    params: types.PaginatedRequestParams | None,
) -> types.ListResourceTemplatesResult:
    """Responde a `resources/templates/list`: la forma genérica de la URI.

    La plantilla describe el patrón `notas://{titulo}` sin enumerar las notas,
    para que el cliente sepa construir la URI de cualquier nota futura.
    """
    return types.ListResourceTemplatesResult(
        resource_templates=[
            types.ResourceTemplate(
                name="nota",
                uri_template=ESQUEMA_URI,
                description="Contenido completo de una nota por su título.",
                mime_type="text/plain",
            )
        ]
    )


async def on_read_resource(
    ctx: ServerRequestContext[Any],
    params: types.ReadResourceRequestParams,
) -> types.ReadResourceResult:
    """Responde a `resources/read`: devuelve el texto íntegro de una nota.

    Es un recurso, no una tool: solo lee, no tiene efectos, y quien decide
    cargarlo es el cliente.
    """
    uri = params.uri

    if not uri.startswith("notas://"):
        raise ValueError(f"URI no soportada: '{uri}'. Formato: {ESQUEMA_URI}")

    titulo = _normalizar_titulo(uri.removeprefix("notas://"))

    # El SDK entrega la URI sin decodificar. Si el título no aparece tal cual,
    # reintentamos tratándolo como percent-encoded, por si el cliente escapó
    # espacios o acentos. Así no rompemos títulos que contengan un '%' literal.
    if titulo not in NOTAS:
        alternativo = unquote(titulo)
        if alternativo in NOTAS:
            titulo = alternativo

    if titulo not in NOTAS:
        disponibles = ", ".join(NOTAS) if NOTAS else "ninguna"
        raise ValueError(
            f"No existe la nota '{titulo}'. Notas disponibles: {disponibles}."
        )

    return types.ReadResourceResult(
        contents=[
            types.TextResourceContents(
                uri=uri,
                text=NOTAS[titulo],
                mime_type="text/plain",
            )
        ]
    )


# ---------------------------------------------------------------------------
# Prompts — los controla el usuario
# ---------------------------------------------------------------------------


async def on_list_prompts(
    ctx: ServerRequestContext[Any],
    params: types.PaginatedRequestParams | None,
) -> types.ListPromptsResult:
    """Responde a `prompts/list`: las plantillas que el usuario puede invocar."""
    return types.ListPromptsResult(
        prompts=[
            types.Prompt(
                name="resumir_notas",
                description="Pide un resumen de todas las notas guardadas.",
                arguments=[],
            )
        ]
    )


async def on_get_prompt(
    ctx: ServerRequestContext[Any],
    params: types.GetPromptRequestParams,
) -> types.GetPromptResult:
    """Responde a `prompts/get`: el texto que se inserta en la conversación.

    Un prompt no ejecuta nada. Devuelve un mensaje; será el modelo quien
    después llame a `listar_notas` por su cuenta.
    """
    if params.name != "resumir_notas":
        raise ValueError(f"Prompt desconocido: '{params.name}'.")

    return types.GetPromptResult(
        description="Resumen de las notas guardadas.",
        messages=[
            types.PromptMessage(
                role="user",
                content=types.TextContent(
                    type="text",
                    text=(
                        "Lee todas las notas guardadas y hazme un resumen "
                        "breve. Agrúpalas por tema y señala si alguna parece "
                        "pendiente de hacer."
                    ),
                ),
            )
        ],
    )


# ---------------------------------------------------------------------------
# Arranque
# ---------------------------------------------------------------------------

# El nombre y la versión se anuncian al cliente durante el handshake
# `initialize`, junto a las capacidades derivadas de los handlers registrados.
servidor = Server(
    "bloc-de-notas",
    version="0.1.0",
    instructions="Bloc de notas en memoria. Las notas se pierden al cerrar el servidor.",
    on_list_tools=on_list_tools,
    on_call_tool=on_call_tool,
    on_list_resources=on_list_resources,
    on_list_resource_templates=on_list_resource_templates,
    on_read_resource=on_read_resource,
    on_list_prompts=on_list_prompts,
    on_get_prompt=on_get_prompt,
)


async def main() -> None:
    """Abre el transporte stdio y atiende peticiones hasta que se cierre."""
    async with stdio_server() as (lectura, escritura):
        await servidor.run(lectura, escritura, servidor.create_initialization_options())


if __name__ == "__main__":
    # Lanzado a mano en una terminal parece colgado: está esperando JSON-RPC
    # por stdin, que es lo esperado. Para probarlo de verdad:
    #   npx @modelcontextprotocol/inspector python server.py
    log.info("Arrancando servidor MCP 'bloc-de-notas' (stdio)")
    asyncio.run(main())
