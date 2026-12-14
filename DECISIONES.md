# Registro de decisiones — LT-20261120-mkop
Inicio: <11:21> · Fin de la Parte 1: <13:22> · Fin: <13:40>

## Supuestos

| #    | Supuesto                                                                                                                                                                                           | Por qué lo asumí                                                                                                                                                                           | Qué cambiaría si es falso                                                                                                                                                                                   |
| ---- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| S-01 | El descuento de crédito de insumos (tope 30 %) se calcula sobre el valor bruto de la compra antes de embargos, y se actualiza en Cartera solo cuando el pago queda en firme.                       | El glosario indica «hasta el 30 % del valor de la compra» y no especifica orden de prelación entre embargo y crédito; en C4 y C8 no coinciden embargo y crédito en el mismo asociado.      | Si el 30 % aplicara sobre el remanente tras embargo o si la prelación legal exigiera descontar primero embargo y limitar crédito al saldo restante, se ajustaría la fórmula en el servicio de cálculo neto. |
| S-02 | Si `ValorNeto <= 0` por suma de deducciones, no se envía transferencia ni se emite cheque, marcando la compra como `PAGADA` con neto 0.                                                            | Ni el banco ni caja emiten pagos por cero o valores negativos.                                                                                                                             | Si tesorería exigiera un comprobante de liquidación en cero en caja, se crearía un estado `LIQUIDADA_SIN_SALDO`.                                                                                            |
| S-03 | Ante un timeout de 30 s en `POST /transferencias` donde `GET /transferencias` sigue devolviendo `NO_ENCONTRADA` tras 4 minutos (caso C6), se deriva a `CHEQUE` en lugar de reintentar otro `POST`. | El banco puede tardar hasta 5 minutos en reflejar la operación y no es idempotente; reintentar antes de confirmar el estado real arriesga duplicar el pago dentro de la ventana de 15 min. | Si el banco garantizara idempotencia por referencia, podría reintentarse un segundo `POST` antes de los 15 minutos.                                                                                         |
| S-04 | La cuenta recaudadora solo recibe fondeos a las 7:00 y 12:30, por lo que entre las 9:00 y las 12:30 el saldo inicial de 25.000.000 es el único disponible.                                         | Indicado explícitamente en los datos sintéticos de la sección 4.1.                                                                                                                         | Si existieran fondeos intradía automáticos, el proceso reevaluaría el saldo antes de pasar a cheque dentro de los 15 minutos.                                                                               |

## Decisiones

### D-01 Procesamiento asíncrono mediante tabla transaccional en SQL Server
- **Tema:** arquitectura
- **Contexto:** La API del banco tarda p95 6 s (hasta > 30 s en 1,5 % de casos), tiene límite de 3 req/s, no es idempotente y no se permite infraestructura nueva antes del comité del 15 de febrero de 2027.
- **Alternativas consideradas:**
  1. Llamada síncrona al banco al firmar la compra: bloquea la tableta y duplica transferencias ante reenvíos por caída de red.
  2. Bróker externo (RabbitMQ / Azure Service Bus): requiere aprobación del comité de arquitectura posterior al inicio del piloto y suma infraestructura nueva.
- **Decisión:** Guardar el pago en la tabla `Pagos` de SQL Server 2019 en la misma transacción del cierre de compra y procesarlo con un servicio en segundo plano dentro de .NET 6.
- **Por qué:** Garantiza atomicidad, cumple la restricción de cero infraestructura nueva y desacopla los tiempos del banco de la operación del punto.
- **Consecuencias y trade-offs:** Requiere bloqueo de fila en SQL Server para coordinar las 2 máquinas virtuales y consulta periódica desde la tableta.
- **Dónde se ve:** `DISENO.md` (secciones 1 y 2) y `adr/ADR-001.md`.

### D-02 Idempotencia mediante restricción única por `CompraId` y bloqueo en BD
- **Tema:** datos
- **Contexto:** Las tabletas reenvían la última acción al recuperar conexión y el balanceador puede dirigir el reintento a la segunda máquina virtual (caso C8).
- **Alternativas consideradas:**
  1. Validación solo en memoria de la aplicación: falla porque hay 2 máquinas virtuales detrás de un balanceador.
  2. Depender de la referencia en el banco: el banco explícitamente acepta `POST` repetidos como transferencias nuevas.
- **Decisión:** Restricción `PRIMARY KEY / UNIQUE` sobre `CompraId` en `Pagos` combinada con transacción bloqueante (`UPDLOCK` / `FOR UPDATE`) al cerrar la compra.
- **Por qué:** Garantiza a nivel de motor relacional que una compra cerrada genere exactamente un único registro de pago.
- **Consecuencias y trade-offs:** Añade contención mínima por fila solo si llegan dos peticiones simultáneas para la misma compra.
- **Dónde se ve:** `DISENO.md` (sección 2) y `poc/payment_engine.py` (`close_and_pay`).

### D-03 Consulta en línea a Cartera en lugar de extracto nocturno
- **Tema:** diseño
- **Contexto:** Los embargos judiciales obligan desde su registro en Cartera; si la cooperativa paga sin retenerlos, responde ante el juzgado (caso C5, embargo registrado a las 10:12 antes de firma a las 10:40).
- **Alternativas consideradas:**
  1. Usar el extracto nocturno de las 2:00 a.m.: rápido y local, pero omite embargos registrados durante el día.
  2. Consultar `ConsultarDeducciones(documento)` al cerrar la compra, con respaldo a cheque si Cartera no responde.
- **Decisión:** Consultar `ConsultarDeducciones` en línea al momento de cerrar la compra.
- **Por qué:** Evita riesgo legal y pérdida patrimonial directa por embargos del mismo día.
- **Consecuencias y trade-offs:** Suma p95 1,8 s al cierre de compra y exige pasar a cheque si Cartera está fuera de horario (antes de 6:00 o después de 20:00) o indisponible.
- **Dónde se ve:** `DISENO.md` (sección 2) y `poc/payment_engine.py`.

### D-04 Control preventivo de saldo recaudador en base de datos
- **Tema:** operación
- **Contexto:** Con 5 rechazos por `FONDOS_INSUFICIENTES` en una misma hora, el banco suspende el canal hasta el día hábil siguiente.
- **Alternativas consideradas:**
  1. Enviar la transferencia y reaccionar si el banco responde `FONDOS_INSUFICIENTES`: arriesga suspender todo el canal de pagos de la cooperativa en horas pico.
  2. Llevar el saldo recaudador en SQL Server bloqueado por transacción y validar `Saldo >= ValorNeto` antes de llamar al `POST`.
- **Decisión:** Validar y reservar el saldo en base de datos antes de invocar `POST /transferencias`, derivando directo a `CHEQUE` si no alcanza (caso C8).
- **Por qué:** Protege la disponibilidad del canal bancario para toda la cooperativa (0 rechazos por fondos).
- **Consecuencias y trade-offs:** Requiere registrar puntualmente los fondeos de Tesorería (7:00 y 12:30) y liberar saldo si una transferencia es rechazada por otro motivo.
- **Dónde se ve:** `DISENO.md` (sección 2) y `poc/payment_engine.py` (`_process_transfer`).

### D-05 Conciliación mediante `GET /transferencias` ante timeouts de 30 segundos
- **Tema:** patrón
- **Contexto:** El 1,5 % de los `POST` no responde en 30 s, el banco tarda hasta 5 minutos en reflejar la operación y no detecta duplicados (casos C2 y C6).
- **Alternativas consideradas:**
  1. Reintentar `POST` inmediatamente tras timeout: provoca doble transferencia si el primer llamado sí entró al banco (como habría ocurrido en C2).
  2. Consultar `GET /transferencias?referencia=` tras el timeout y derivar a `CHEQUE` si no se confirma dentro de los 15 minutos desde la firma.
- **Decisión:** Prohibir reintentos ciegos de `POST` tras timeout; conciliar con `GET` y usar el límite de 15 minutos como respaldo hacia cheque.
- **Por qué:** Elimina el riesgo de transferencias duplicadas irrecuperables y cumple el SLA de resolución al asociado.
- **Consecuencias y trade-offs:** En casos de timeout prolongado (C6), el asociado recibe cheque en lugar de transferencia.
- **Dónde se ve:** `DISENO.md` (sección 2) y `poc/payment_engine.py`.

### D-06 Stack de la Prueba de Concepto (Python + PostgreSQL) vs. Sistema Productivo (.NET 6 + SQL Server) y descarte de Odoo
- **Tema:** stack
- **Contexto:** El enunciado exige diseñar sobre el sistema existente (.NET 6 + SQL Server), pero autoriza otro lenguaje aprobado para la PoC de hasta 200 líneas.
- **Alternativas consideradas:**
  1. Montar un proyecto .NET 6 + SQL Server local desde cero para la PoC: consume demasiado tiempo de configuración dentro de los 120 minutos.
  2. Usar Odoo para producción o PoC: introduce un ERP externo, licencias y nueva infraestructura prohibida antes del comité de febrero, además de sobrecarga innecesaria para 200 líneas.
  3. Python + PostgreSQL con `pytest` para la PoC, manteniendo el diseño productivo en .NET 6 + SQL Server 2019.
- **Decisión:** Diseñar la solución productiva en .NET 6 + SQL Server 2019 y construir la PoC en Python + PostgreSQL (< 160 líneas).
- **Por qué:** Respeta todas las restricciones del equipo y arquitectura en producción, y permite demostrar con pruebas automatizadas rápidas todas las reglas críticas en el tiempo disponible.
- **Consecuencias y trade-offs:** La PoC valida el algoritmo, la persistencia relacional y las reglas de negocio, requiriendo traducción a C#/.NET 6 durante los Sprints 1 a 3.
- **Dónde se ve:** `DISENO.md`, `adr/ADR-001.md` y `poc/`.

### D-07 Priorización de deuda técnica enfocada en estabilidad y auditoría (descarte de microservicios DT-3)
- **Tema:** proceso
- **Contexto:** Capacidad de 40 días-persona en Q1 2027, hallazgo de revisoría fiscal con plazo al 31 de marzo de 2027 (DT-2) y solicitud del director de tecnología de iniciar microservicios (DT-3, 90 días).
- **Alternativas consideradas:**
  1. Iniciar migración a microservicios (DT-3): excede presupuesto (90 > 40 días), requiere infraestructura bloqueada por comité y no ataca las causas reales de los defectos.
  2. Invertir 37 días en DT-2, DT-1, DT-6, DT-8 y DT-7, dejando 3 días de contingencia.
- **Decisión:** Descartar DT-3 y ejecutar los 5 elementos de mayor impacto financiero, legal y operativo dentro del monolito.
- **Por qué:** Resuelve el hallazgo legal antes de marzo, elimina las fuentes de \$100M en pérdidas históricas y estabiliza los despliegues antes del piloto.
- **Consecuencias y trade-offs:** Se posponen DT-4 (.NET 8) y DT-5 (báscula) para Q2 2027.
- **Dónde se ve:** `DEUDA-TECNICA.md`.
