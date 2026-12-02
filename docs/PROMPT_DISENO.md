# Prompt de diseño — MesaLibreUD

Prompt para rediseñar la interfaz de **MesaLibreUD** de forma profesional. Úsalo
tal cual para un diseñador o una herramienta de diseño asistida.

---

## 1. Qué es el producto

MesaLibreUD es un sistema de **reserva de cupos de almuerzo** para el comedor de
una universidad. Un estudiante pide un cupo para un **turno** (fecha + hora) que
tiene un número limitado de almuerzos:

- Si hay espacio → su solicitud queda **confirmada**.
- Si no hay espacio → entra a una **lista de espera** ordenada por hora de
  solicitud.
- Si alguien **cancela** una reserva confirmada, el cupo pasa **automáticamente**
  a la primera persona en espera (sin intervención manual).
- El personal del comedor **registra los retiros** (cuando la persona recoge su
  almuerzo) y consulta un **tablero en vivo** por turno.

Es una herramienta interna de la universidad, de uso rápido y móvil (los
estudiantes la usan desde el celular, el personal desde una tablet o PC).

## 2. Roles y necesidades

| Rol | Qué necesita hacer | Qué ve |
|---|---|---|
| **Estudiante** | Solicitar cupo, ver el estado de su solicitud, cancelar | Solo su propia información |
| **Personal** | Registrar retiros, ver el tablero del turno | Todo el turno (entregas, pendientes, espera) |
| **Administrador** | Crear turnos (fecha, hora, cupos) | Panel de administración |

No hay registro público: las cuentas se crean internamente. Los roles se
distinguen por lo que ven después de iniciar sesión.

## 3. Pantallas

### 3.1 Login
- Campos: usuario y contraseña, botón "Entrar".
- Mensaje de error claro si falla.
- Sin registro ni "recuperar contraseña" (el alcance no lo incluye).
- Fondo sobrio con la marca de la universidad.

### 3.2 Panel del estudiante (pantalla principal)
- Saludo con el **nombre** del estudiante.
- Sección **"Turnos disponibles"**: lista/tabla de turnos abiertos con:
  - fecha y hora del turno,
  - **cupos totales** y **cupos libres** (bien visibles),
  - el **estado de mi solicitud** para ese turno (badge) o "Sin solicitud",
  - mi **posición en la lista de espera** si estoy en espera (ej. "Puesto 2"),
  - acción contextual: **"Solicitar cupo"** (si no tengo solicitud activa),
    **"Ver detalle"** y **"Cancelar"** (si tengo una confirmada o en espera).
- Sección **"Historial de mis solicitudes"**: todas las solicitudes pasadas con
  su estado.

### 3.3 Detalle de una solicitud
- Datos: turno, **estado** (badge grande), fecha de solicitud, fecha de
  confirmación, posición en espera.
- **Historial de eventos** (bitácora): "Solicitada → Confirmada", "Puesta en
  espera → Cupo reasignado", etc., en orden cronológico. Es clave para que el
  estudiante entienda qué pasó con su cupo (especialmente la reasignación).
- Botón **"Cancelar reserva"** si aún es cancelable.

### 3.4 Panel del personal (lista de turnos)
- Lista/tabla de todos los turnos, cada fila con un **resumen**:
  - fecha y hora,
  - cupos totales,
  - **entregados**, **pendientes de retiro**, **en espera**, **cupos libres**.
- Botón **"Abrir tablero"** en cada fila.
- Idealmente un indicador visual rápido (p. ej., color) de si el turno está
  lleno o con cupos libres.

### 3.5 Tablero del turno (personal) — la pantalla más importante
- Encabezado: fecha, hora, cupos totales y estado del turno.
- **Resumen con 4 números grandes**: Entregados · Pendientes de retiro ·
  Cupos libres · En espera.
- Sección **"Pendientes de retiro"**: lista de personas confirmadas, con botón
  **"Registrar retiro"** por cada una (acción de un toque).
- Sección **"Entregados"**: quién ya recogió y a qué hora.
- Sección **"Lista de espera"**: ordenada, con la posición de cada persona.
- Sección **"Cupos reasignados"**: quién recibió un cupo liberado y de quién
  (ej. "Camila ← cupo de Ana").
- Debe funcionar bien en tablet (botones grandes, fácil de tocar).

### 3.6 Administración (crear turnos)
- Formulario para crear un turno: **fecha**, **hora** y **número de almuerzos**
  (cupos), y activar/cerrar.
- Lista de turnos existentes.
- Solo accesible para el administrador.

## 4. Estados de una reserva (colores de badges)

| Estado | Significado | Color sugerido |
|---|---|---|
| `EN_ESPERA` | En lista de espera | Ámbar |
| `CONFIRMADA` | Cupo asegurado | Verde |
| `ENTREGADA` | Ya recogió el almuerzo | Azul / gris |
| `CANCELADA` | Cancelada | Rojo |
| `EXPIRADA` | Turno cerrado sin cupo | Gris |

Los badges deben ser consistentes en TODAS las pantallas.

## 5. Flujos clave a comunicar visualmente

1. **Solicitar**: el estudiante toca "Solicitar cupo" → ve al instante si quedó
   *confirmado* o *en espera* (mensaje claro, no solo un badge).
2. **Reasignación**: cuando una reserva confirmada se cancela, el primero en
   espera sube automáticamente a *confirmado*. El detalle del estudiante debe
   mostrar este evento ("Cupo reasignado").
3. **Retiro**: el personal toca "Registrar retiro" → la persona pasa a
   *entregado* y desaparece de "pendientes".
4. **Tablero en vivo**: los 4 números del tablero y las listas siempre reflejan
   el estado actual (sin pasos manuales de refresco confusos).

## 6. Dirección de estilo

- **Tono**: universitario, limpio, confiable y moderno. Nada recargado.
- **Paleta**: azul institucional como color primario (confianza), con verdes
  (éxito/confirmado), ámbar (espera) y rojo (cancelado). Fondo claro.
- **Tipografía**: sans-serif legible; jerarquía clara con títulos, subtítulos y
  números grandes para las métricas del tablero.
- **Componentes**: tarjetas para los turnos, badges de estado, tablas limpias,
  botones primarios/secundarios/peligro.
- **Densidad**: pocos elementos por pantalla en móvil; el tablero del personal
  puede ser más denso pero con acciones grandes.
- **Mobile-first**: el panel del estudiante se usa desde el celular; el del
  personal desde tablet/PC.

## 7. Accesibilidad y calidad (requisitos)

- Contraste AA (WCAG 2.2), foco visible, etiquetas en formularios, texto
  alternativo donde aplique.
- Estados vacíos con mensaje (ej. "No hay turnos abiertos", "No hay personas en
  espera").
- Mensajes de éxito/error claros y contextuales.
- Responsive: una columna en móvil, tablas que se adaptan en pantallas anchas.

## 8. Datos de ejemplo para maquetar

- Turnos: varios días y horas (p. ej., 11:00, 11:30, 12:00, 12:30, 13:00) con
  distinto número de cupos.
- Estudiantes: Ana, Bruno, Camila (y más) con solicitudes en distintos estados.
- Un turno "lleno" con lista de espera y una reasignación visible, para mostrar
  el flujo completo en el tablero.
