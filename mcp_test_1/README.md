# Servidor MCP base (Python)

Proyecto mínimo y funcional de un servidor MCP. Expone un bloc de notas en
memoria usando las tres primitivas del protocolo: tools, resources y prompts.

- **[MCP.md](MCP.md)** — Qué es MCP: explicación sencilla, luego técnica,
  casos de uso, ventajas y desventajas.
- **[server.py](server.py)** — El servidor, comentado línea a línea.

## Instalación

```bash
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Probar con el MCP Inspector

La forma más rápida de ver las herramientas y ejecutarlas a mano, sin pasar
por ningún modelo. Requiere Node instalado.

```bash
npx @modelcontextprotocol/inspector python server.py
```

Abre la URL que imprime, pulsa **Connect**, y en la pestaña **Tools** verás
`crear_nota`, `listar_notas` y `borrar_nota`.

## Conectarlo a Claude Desktop

Edita el fichero de configuración:

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "bloc-de-notas": {
      "command": "/ruta/absoluta/al/proyecto/.venv/bin/python",
      "args": ["/ruta/absoluta/al/proyecto/server.py"]
    }
  }
}
```

Usa **rutas absolutas** en ambos campos y reinicia Claude Desktop.

## Qué contiene el servidor

| Elemento | Tipo | Qué hace |
|---|---|---|
| `crear_nota` | tool | Guarda una nota con título y contenido |
| `listar_notas` | tool | Devuelve todas las notas con un extracto |
| `borrar_nota` | tool | Elimina una nota por título |
| `notas://{titulo}` | resource | Contenido completo de una nota |
| `resumir_notas` | prompt | Plantilla para pedir un resumen |

## Reglas que no debes romper

1. **Nunca uses `print()`.** En transporte stdio, stdout está reservado para
   el protocolo JSON-RPC. Todo log va a stderr (ya configurado en `server.py`).
2. **El docstring de una tool es un prompt.** Es lo único que lee el modelo
   para decidir si la usa. Escríbelo pensando en él.
3. **Valida siempre los parámetros.** Los genera un modelo, no un formulario.
4. **Lanza excepciones con mensajes útiles.** El modelo las lee y puede
   corregirse solo.

## Siguientes pasos

- Sustituye el diccionario `NOTAS` por una base de datos o un servicio real.
- Mueve la configuración (credenciales, rutas) a variables de entorno.
- Añade validación de rutas si trabajas con ficheros (evitar `../`).
- Escribe un `SPEC.md` con el contrato de cada herramienta antes de ampliarlo.
