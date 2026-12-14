# Diseño de Pago Inmediato en Cosecha — LT-20261120-mkop

## 1. Arquitectura y Componentes (Monolito .NET 6 + SQL Server 2019)

Dado que no se permiten componentes de infraestructura nuevos antes del comité del 15 de febrero de 2027 ni licencias adicionales, la solución se integra dentro del monolito existente de **Cosecha** aprovechando SQL Server 2019.

### Componentes modificados y nuevos
1. **Módulo de Cierre de Compra (Modificado):** Al recibir las firmas del asociado y del analista, cambia la compra a `CERRADA`, consulta deducciones vigentes y crea en la misma transacción el registro inicial del pago.
2. **Cliente de Cartera (Nuevo):** Consume `ConsultarDeducciones(documento)` (timeout 5 s). No usa el extracto nocturno de las 2:00 a.m. para garantizar que todo embargo registrado antes de la firma sea retenido.
3. **Tabla `Pagos` e `IntentosBanco` en SQL Server (Nuevo):**
   - `Pagos`: almacena `CompraId` (índice único), `AsociadoId`, `ValorBruto`, `ValorEmbargo`, `ValorCredito`, `ValorNeto`, `MedioPago` (`TRANSFERENCIA` | `CHEQUE`), `Estado` (`PENDIENTE` | `EN_PROCESO` | `PAGADA` | `CHEQUE`), `Referencia` (máx. 20 caracteres, ej. `COMPRA-000123`) y `FechaFirma`.
   - `IntentosBanco`: bitácora de auditoría con cada llamado (`POST` o `GET`), hora, código de respuesta y mensaje del banco.
4. **Control de Saldo Recaudador en SQL Server (Nuevo):** Tabla que registra el saldo disponible desde el fondeo de Tesorería (7:00 y 12:30) y descuenta cada transferencia enviada o en curso para evitar envíos sin fondos.
5. **Proceso en Segundo Plano de Pagos (Nuevo - `BackgroundService` en .NET 6):** Tarea interna que lee pagos `PENDIENTE`, controla el límite de 3 llamados por segundo al banco, ejecuta las transferencias y actualiza la vista de estado para la tableta.

---

## 2. Flujo paso a paso (De la liquidación a la confirmación)

1. **Liquidación y Firma:** El analista registra muestra, humedad, factor de rendimiento y peso. Si hay reliquidación (6 % de los casos), se actualiza el valor de la compra mientras siga abierta. Cuando el asociado y el analista firman, la compra pasa a `CERRADA`.
2. **Idempotencia ante reenvíos de tableta:** Al recibir la petición de cierre en cualquiera de las 2 máquinas virtuales, se abre una transacción SQL con bloqueo sobre la compra (`UPDLOCK`). Si la compra ya está `CERRADA`, se devuelve el estado actual sin reprocesar (evita pagos dobles si la tableta reenvía por caída de red).
3. **Cálculo del Valor Neto:**
   - Se llama a `ConsultarDeducciones(documento)` en Cartera. Si Cartera no responde o está fuera de horario, el pago se marca directamente como `CHEQUE` para no arriesgar un pago sin retener embargos.
   - **Embargo:** `ValorEmbargo = ValorCompra * (PorcentajeEmbargo / 100)`.
   - **Crédito de insumos:** Sobre el valor de la compra se descuenta el saldo vencido con tope del 30 %: `ValorCredito = min(SaldoVencido, ValorCompra * 0.30)`.
   - **Neto:** `ValorNeto = ValorCompra - ValorEmbargo - ValorCredito`.
4. **Decisión Transferencia vs. Cheque:**
   - Si **ValorNeto <= 0**: No se llama al banco ni se emite cheque (no hay dinero por entregar al asociado); el pago queda cerrado/liquidado en PAGADA con valor neto 0 (cubierto 100 % por deducciones).
   - Si **ValorNeto > 0 pero el asociado no tiene cuenta validada**: El pago nace directamente en estado CHEQUE por ese ValorNeto.
   - Si tiene cuenta validada, el pago nace en estado `PENDIENTE` (de transferencia) y responde de inmediato a la tableta.
5. **Envío y Confirmación con el Banco (Segundo plano):**
   - El proceso toma los pagos `PENDIENTE` en orden de firma, respetando un máximo de **3 llamados por segundo** hacia la API del Banco Cordillera (contando tanto `POST` como `GET`).
   - **Control de tiempo (15 min):** Si han pasado más de 15 minutos desde `FechaFirma` sin poder enviar el `POST`, pasa automáticamente a `CHEQUE`.
   - **Control de saldo:** Verifica en SQL Server que `SaldoRecaudador >= ValorNeto`. Si no alcanza, no llama al banco (protegiendo el canal de la suspensión por 5 rechazos) y pasa el pago a `CHEQUE`.
   - **Llamado `POST /transferencias`:** Descuenta preventivamente el saldo en BD, registra el intento y espera hasta 30 s.
     - Si responde `EXITOSA`: pasa el pago a `PAGADA` y la tableta lo muestra al refrescar.
     - Si responde `RECHAZADA`: libera el saldo reservado y pasa el pago a `CHEQUE`.
     - **Si no responde en 30 s (Timeout):** No envía otro `POST`. Marca el pago como `VERIFICANDO` y consulta `GET /transferencias?referencia=` cada 30 segundos hasta cumplir 5 minutos desde el intento. Si aparece `EXITOSA`, pasa a `PAGADA`; si sigue `NO_ENCONTRADA` o `RECHAZADA` y no han pasado 15 min desde la firma, permite un reintento o pasa a `CHEQUE`.

---

## 3. Seguridad y Protección de Datos (Ley 1581 de 2012)

- **En reposo:** Las columnas de número de cuenta y documento de identidad en SQL Server se almacenan cifradas (TDE / cifrado a nivel de columna).
- **En registros y pantallas:** Toda bitácora (`IntentosBanco`, logs de aplicación) y respuesta hacia la tableta enmascara la cuenta y el documento mostrando solo los últimos 4 dígitos (ej. `****4410`).
- **Credenciales:** Las llaves de acceso al Banco Cordillera y Cartera se guardan en variables de entorno seguras del servidor en Manizales, nunca en el código fuente.

---

## 4. Plan de Implementación por Sprints (Equipo y Restricciones)

**Equipo:** 1 Líder Técnico, 2 Devs Senior (S1, S2), 2 Devs Junior (J1, J2), 1 QA, 0.5 DBA.
**Restricción clave:** Congelación de despliegues del **1 de diciembre al 15 de enero**. El código se construye en los Sprints 1 a 3 y se despliega en la ventana del **último sábado de enero (30 de enero de 2027)** para iniciar el piloto el **lunes 1 de febrero**.

| Sprint       | Fechas                                | Tareas principales                                                                                                                                                                                                                                                                | Responsables              | Dependencias y Riesgos                                                                                                                     |
| ------------ | ------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| **Sprint 1** | 23 Nov – 04 Dic                       | - Diseño final de tablas `Pagos`, `IntentosBanco` y `SaldoRecaudador` con índices.<br>- Contrato e integración con `ConsultarDeducciones` de Cartera.<br>- Cálculo del valor neto (embargos y tope 30 % crédito) con pruebas unitarias.                                           | DBA + S1 + J1             | Depende de credenciales de pruebas de Cartera. Riesgo: indisponibilidad de Cartera fuera de horario (mitigado con fallback a cheque).      |
| **Sprint 2** | 07 Dic – 18 Dic *(Sin despliegue)*    | - Bloqueo transaccional al cerrar compra e idempotencia por `CompraId`.<br>- Proceso en segundo plano con control de 3 llamados/seg y reserva de saldo.<br>- Enmascaramiento de cuentas y cifrado en BD.                                                                          | S1 + S2 + DBA             | Código queda en rama de integración por congelación de cosecha. Riesgo: concurrencia entre las 2 VMs (mitigado con bloqueo en SQL Server). |
| **Sprint 3** | 05 Ene – 15 Ene *(Sin despliegue)*    | - Manejo de timeouts de 30 s y conciliación por `GET /transferencias?referencia=`.<br>- Regla de vencimiento a los 15 min hacia `CHEQUE`.<br>- Ajustes visuales en tableta (estado del pago y confirmación).                                                                      | S2 + J1 + J2              | Depende de simulador del banco para probar timeouts de 30 s y errores de fondos.                                                           |
| **Sprint 4** | 18 Ene – 29 Ene *(Despliegue 30 Ene)* | - Pruebas integrales de carga (simulando pico de 610 compras/hora).<br>- Pruebas de aceptación con QA en ambiente previo.<br>- Despliegue controlado en ventana del sábado 30 de enero y activación de bandera solo para los 3 puntos piloto (Palestina, Santa Rosa, Belalcázar). | Todo el equipo + QA + DBA | Riesgo: fallo en script de BD durante despliegue (mitigado con scripts versionados y plan de reversión probado por el DBA).                |

---

## 5. Operación y Verificación de Atributos de Calidad

| Atributo de Calidad               | Qué se mide                                                                                 | Umbral objetivo                                               | Cuándo y cómo se verifica                                                                                           |
| --------------------------------- | ------------------------------------------------------------------------------------------- | ------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| **Tiempo de confirmación**        | Tiempo desde `FechaFirma` hasta estado `PAGADA`.                                            | **p90 ≤ 5 minutos**                                           | En pruebas de carga en Sprint 4 y mediante consulta diaria sobre `Pagos` durante el piloto.                         |
| **Capacidad de carga**            | Procesamiento de compras cerradas por hora.                                                 | **610 compras/hora** (10,2/min) sin superar 3 req/s al banco. | Prueba de estrés en Sprint 4 simulando las 22 oficinas en paralelo.                                                 |
| **Pago único (Integridad)**       | Compras con más de 1 transferencia `EXITOSA` o pagadas sin estar `CERRADA`.                 | **0 duplicados**                                              | Pruebas automatizadas de concurrencia (reenvíos simultáneos a 2 VMs) + auditoría diaria en `IntentosBanco`.         |
| **Cumplimiento de embargos**      | Compras pagadas sin retener un embargo registrado antes de la firma.                        | **0 incumplimientos**                                         | Pruebas de integración en Sprint 1 con casos de embargo registrado minutos antes de la firma.                       |
| **Protección del canal bancario** | Rechazos por `FONDOS_INSUFICIENTES` enviados al banco.                                      | **0 rechazos/hora** (límite banco: 5/hora)                    | Pruebas unitarias y de simulación cuando el saldo es menor al valor neto (debe ir directo a cheque).                |
| **Disponibilidad del pago**       | Porcentaje de tiempo operativo en horario de atención (7:00–19:00), con respaldo de cheque. | **≥ 99,5 % mensual**                                          | Monitoreo de salud del proceso en segundo plano y alertas si la cola de `PENDIENTE` supera 5 minutos de antigüedad. |
