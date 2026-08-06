# Qué es MCP (Model Context Protocol)

## 1. La versión sencilla

Un modelo de lenguaje, por sí solo, solo sabe generar texto. No puede leer tus
ficheros, consultar tu base de datos ni enviar un correo. Vive encerrado en la
conversación.

MCP es el estándar que le abre la puerta. Es un protocolo abierto que define
cómo un modelo se conecta a herramientas y datos del mundo real.

### El problema que resuelve

Imagina 5 aplicaciones de IA que quieren conectarse a 10 servicios distintos
(Drive, GitHub, tu base de datos, un servidor FTP...). Sin un estándar común
hacen falta **50 integraciones**, cada una con su propio formato. Cada
aplicación reinventa el mismo conector para el mismo servicio.

Con un protocolo común pasas a **5 + 10**: cada aplicación habla MCP, cada
servicio expone MCP, y cualquiera se conecta con cualquiera.

> La analogía más usada: **MCP es el USB-C de las aplicaciones de IA**. Antes
> cada dispositivo traía su cargador propietario; ahora hay un conector común
> y da igual la marca.

### Un ejemplo concreto

Sin MCP:

```
Usuario: "¿Qué ficheros hay en el servidor?"
Modelo:  "No tengo acceso a tu servidor."
```

Con un servidor MCP conectado:

```
Usuario: "¿Qué ficheros hay en el servidor?"
Modelo:  [llama a la herramienta listar_ficheros("/")]
Servidor MCP: [se conecta por FTP, lista el directorio, devuelve el resultado]
Modelo:  "Hay 3 ficheros: informe.pdf, notas.txt y backup.zip"
```

El modelo no sabe nada de FTP. Solo sabe que existe una herramienta llamada
`listar_ficheros`, qué parámetros acepta y para qué sirve. El servidor MCP se
encarga del resto.

---

## 2. La versión técnica

### Arquitectura

MCP sigue una arquitectura cliente-servidor con tres roles:

| Rol | Qué es | Ejemplo |
|---|---|---|
| **Host** | La aplicación donde ocurre la conversación | Claude Desktop, Claude Code, un IDE, tu agente |
| **Cliente** | Componente dentro del host que mantiene una conexión 1:1 con cada servidor | Gestionado por el SDK |
| **Servidor** | Programa que expone capacidades concretas | Lo que escribes tú |

Un host puede tener varios clientes conectados a varios servidores a la vez.
Cada conexión es independiente y aislada.

### Las tres primitivas

Un servidor MCP puede exponer tres tipos de capacidad. La diferencia clave
está en **quién decide usarlas**:

| Primitiva | Quién la controla | Analogía | Uso típico |
|---|---|---|---|
| **Tools** | El modelo | Una función | `crear_nota()`, `enviar_email()`, `consultar_bd()` |
| **Resources** | El cliente / la app | Un fichero | Contenido de un documento, esquema de una tabla |
| **Prompts** | El usuario | Un comando de barra | Plantilla `/revisar-pr` |

Las **tools** son las más habituales y las que dan poder real al modelo: son
acciones con efectos. Los **resources** son de solo lectura y sirven para
cargar contexto. Los **prompts** son plantillas que el usuario invoca a mano.

### Capa de transporte

Por debajo, la comunicación es **JSON-RPC 2.0** sobre uno de dos transportes:

**stdio** — El servidor corre como subproceso local. Cliente y servidor se
hablan por entrada y salida estándar. Es el modo habitual para servidores
locales, y no requiere red ni autenticación.

> ⚠️ Consecuencia crítica: **stdout está reservado para el protocolo**. Un
> `print()` en tu servidor inyecta basura en el canal JSON-RPC y rompe la
> conexión. Todo log debe ir a **stderr**.

**HTTP** (streamable HTTP / SSE) — Para servidores remotos, accesibles por red.
Aquí sí aparecen autenticación (OAuth), CORS y todo lo que implica exponer un
servicio.

### Ciclo de vida de una conexión

```
1. HANDSHAKE
   Cliente → initialize (versión de protocolo, capacidades)
   Servidor → respuesta (nombre, versión, qué primitivas soporta)
   Cliente → initialized

2. DESCUBRIMIENTO
   Cliente → tools/list
   Servidor → [{name, description, inputSchema}, ...]

3. USO
   El modelo decide llamar a una herramienta
   Cliente → tools/call {name, arguments}
   Servidor → resultado (o error)

4. CIERRE
   Se cierra el proceso o la conexión HTTP
```

### Qué ve realmente el modelo

Esto es lo más importante de entender. El servidor **no le envía tu código al
modelo**. Le envía únicamente tres cosas por cada herramienta:

1. **Nombre** — `crear_nota`
2. **Descripción** en lenguaje natural — el docstring de la función
3. **Esquema de entrada** en JSON Schema — generado desde la firma

Con eso, y solo con eso, el modelo decide si tu herramienta sirve y qué
valores rellenar.

**Corolario práctico:** la descripción de una tool no es un comentario
interno, **es un prompt**. Escribirla deprisa al final es la causa número uno
de que un servidor MCP "funcione" pero el modelo nunca lo use bien.

---

## 3. Casos de uso habituales

**Acceso a datos privados**
Bases de datos, sistemas de ficheros, wikis internas, Drive. El modelo consulta
información que no estaba en su entrenamiento.

**Herramientas de desarrollo**
GitHub, Jira, Sentry, logs, CI. Un agente puede leer un ticket, mirar el
código, proponer un cambio y abrir un PR.

**Automatización de escritorio**
Calendario, correo, Slack, notas. "Busca los huecos comunes de esta semana y
propón una reunión".

**Sistemas legacy**
Envolver un servicio antiguo (FTP, SOAP, un CRM propietario) y darle una
interfaz que un modelo entiende, sin tocar el sistema original.

**Consultas en lenguaje natural sobre datos**
El modelo traduce "ventas del último trimestre por región" en la consulta que
tu servidor sabe ejecutar.

---

## 4. Objetivos del protocolo

- **Interoperabilidad** — Un servidor escrito una vez funciona en cualquier
  host que hable MCP, no solo en Claude.
- **Reducir el acoplamiento** — De N×M integraciones a N+M.
- **Separar responsabilidades** — El servidor gestiona credenciales y lógica de
  acceso; el modelo solo ve una interfaz limpia.
- **Contexto bajo demanda** — En lugar de meter todo en el prompt, el modelo
  pide lo que necesita cuando lo necesita.
- **Portabilidad del ecosistema** — Cambiar de modelo o de aplicación no
  obliga a reescribir las integraciones.

---

## 5. Ventajas

**Se escribe una vez y sirve en todas partes**
El mismo servidor funciona en Claude Desktop, Claude Code, IDEs y agentes
propios.

**Aísla las credenciales**
Las contraseñas viven en la configuración del servidor, no en el prompt ni en
la conversación. El modelo nunca las ve.

**Composición**
Varios servidores pequeños y especializados se combinan mejor que un
monolito. El modelo puede encadenar herramientas de servidores distintos.

**Punto de control de seguridad**
El servidor decide qué se puede hacer. Puedes exponer solo lectura, validar
rutas, limitar tamaños o pedir confirmación, todo del lado del servidor.

**Curva de entrada baja**
Con FastMCP en Python, una herramienta es una función decorada. El esquema y
la descripción se generan solos desde la firma y el docstring.

**Depurable**
Es JSON-RPC sobre texto plano. Puedes leer el tráfico, y el MCP Inspector
permite ejecutar herramientas a mano sin pasar por el modelo.

---

## 6. Desventajas y límites

**Consume ventana de contexto**
Cada herramienta registrada ocupa tokens en el prompt del sistema, siempre,
aunque no se use. Con muchos servidores conectados, el coste es real y la
precisión de selección del modelo baja.

**El modelo puede equivocarse al elegir**
Nada garantiza que llame a la herramienta correcta con los parámetros
correctos. Herramientas con nombres parecidos o descripciones vagas se
confunden entre sí.

**Superficie de ataque nueva**
Un servidor con permisos de escritura o borrado es una herramienta poderosa
en manos de un sistema no determinista. Además existe el riesgo de
**inyección de prompt indirecta**: contenido malicioso dentro de los datos
que devuelve el servidor puede intentar dar instrucciones al modelo.

**Protocolo joven**
Nació a finales de 2024. La especificación evoluciona rápido, los SDKs
introducen cambios que rompen compatibilidad, y el soporte de las primitivas
varía entre clientes. Conviene fijar versiones.

**Latencia acumulada**
Cada llamada es una ida y vuelta. Un flujo de cinco llamadas encadenadas se
nota, sobre todo si el backend es lento.

**Gestión operativa**
Cada servidor es un proceso que hay que instalar, configurar y mantener. Con
diez servidores conectados, eso es infraestructura.

**No sustituye a una API bien hecha**
Si el consumidor es determinista, MCP añade una capa de indirección sin
aportar nada. Su valor aparece cuando quien decide es un modelo.

---

## 7. Cuándo usar MCP y cuándo no

| Úsalo si... | No lo uses si... |
|---|---|
| Quieres que un modelo acceda a datos o acciones externas | El consumidor es código determinista → usa una API normal |
| Quieres reutilizar la integración en varios clientes | Solo lo necesita una app y nunca cambiará |
| Necesitas aislar credenciales del prompt | La operación es de altísima frecuencia y baja latencia |
| El flujo es exploratorio y no sabes de antemano qué hará falta | Los pasos son fijos y conocidos → un script es más simple |

---

## Referencias

- Especificación: <https://modelcontextprotocol.io>
- SDK de Python: <https://github.com/modelcontextprotocol/python-sdk>
- MCP Inspector: `npx @modelcontextprotocol/inspector`
