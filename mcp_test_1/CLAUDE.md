# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Estado actual del proyecto

Proyecto didáctico de un **servidor MCP en Python**. `server.py` implementa la
spec del README: tools `crear_nota` / `listar_notas` / `borrar_nota`, resource
`notas://{titulo}` y prompt `resumir_notas`. Entorno: `.venv` con Python 3.13 y
`mcp 2.0.0`. No hay tests, linter ni `pyproject.toml`.

## Comandos

Entorno (Windows, PowerShell — es el shell de este equipo):

```powershell
.venv\Scripts\activate
pip install -r requirements.txt
```

Probar el servidor a mano, sin pasar por ningún modelo (requiere Node):

```powershell
npx @modelcontextprotocol/inspector python server.py
```

Es el bucle de desarrollo principal: abre la URL que imprime, pulsa **Connect**
y ejecuta las tools desde la pestaña *Tools*.

Ejecutar `python server.py` directamente no da salida útil: se queda esperando
JSON-RPC por stdin.

## Arquitectura

Servidor MCP con transporte **stdio**, pensado para arrancar como subproceso de
un host (Claude Desktop, Inspector). Estado en memoria: un diccionario `NOTAS`
que se pierde al cerrar el proceso.

Usa la **API de bajo nivel** (`mcp.server.Server`), no la de alto nivel
(`MCPServer`, antes FastMCP). Consecuencias al tocar el código:

- Los handlers **no se registran con decoradores**: en mcp 2.x se pasan al
  constructor como callbacks `on_list_tools`, `on_call_tool`, `on_read_resource`…
  (la API con `@server.list_tools()` es de mcp 1.x y aquí no aplica).
- El **JSON Schema de cada tool se escribe a mano** en `on_list_tools`, y el
  despacho por nombre es un `if` explícito en `on_call_tool`. Añadir una tool
  son ambos sitios, más su función `_nombre()`.
- Los campos del protocolo son **snake_case** (`input_schema`, `uri_template`,
  `mime_type`) — cambió en 2.0 respecto a los ejemplos en camelCase que circulan.
- Un fallo de tool se devuelve como `CallToolResult(is_error=True)`, no como
  excepción: así el modelo lee el motivo y reintenta. En resources sí se lanza
  `ValueError`, que el SDK convierte en error JSON-RPC.

Las tres primitivas de MCP se distinguen por **quién decide invocarlas** —
elegir la correcta es la decisión de diseño central al añadir una capacidad:

| Primitiva | La controla | Para qué |
|---|---|---|
| tool | el modelo | acciones con efectos |
| resource | el cliente/app | lectura de contexto |
| prompt | el usuario | plantillas invocadas a mano |

`MCP.md` es la referencia conceptual completa (arquitectura, ciclo de vida de
la conexión, límites del protocolo). Léelo antes de ampliar el servidor.

## Reglas que no se rompen

Vienen del README y son consecuencia directa del transporte stdio y de cómo el
modelo consume el servidor:

1. **Nunca `print()`.** En stdio, stdout está reservado al canal JSON-RPC; un
   `print()` corrompe el protocolo y tira la conexión. Todo log va a **stderr**.
2. **El docstring de una tool es un prompt.** El modelo solo recibe nombre,
   docstring y JSON Schema de la firma — nunca el código. Un docstring vago es
   la causa principal de que una tool funcione pero el modelo no la use bien.
3. **Validar siempre los parámetros**: los genera un modelo, no un formulario.
4. **Excepciones con mensajes útiles**: el modelo las lee y se autocorrige.

## Idioma

Documentación, docstrings, nombres de tools y mensajes de error en **español**
(`crear_nota`, no `create_note`). Mantener esa consistencia.
