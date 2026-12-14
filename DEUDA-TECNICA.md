# Plan de Deuda Técnica — Primer Trimestre 2027

**Capacidad autorizada:** 40 días-persona (20 % del equipo en Q1 2027).
**Objetivo:** Reducir defectos en producción (52 en el último semestre), eliminar pérdidas económicas directas y cumplir hallazgos de auditoría antes de su vencimiento.

## 1. Respuesta a la propuesta de migrar a microservicios (DT-3)
**Decisión:** **No se incluye DT-3 en Q1 2027.**
**Justificación basada en evidencia:**
1. **Inviabilidad financiera y de capacidad:** DT-3 cuesta **90 días-persona**, superando en más del doble todo el presupuesto autorizado para el trimestre (40 días-persona).
2. **Diagnóstico equivocado de la causa raíz:** Los datos demuestran que los 52 defectos y los 3 despliegues revertidos no ocurren por ser un monolito, sino por **0 % de pruebas en liquidación** (DT-6: 12 defectos), **carga manual de precios por SQL** (DT-1: 11 defectos y \$86M perdidos) y **despliegues manuales sin control** (DT-8: 2 de 3 reversiones por omitir scripts SQL).
3. **Bloqueo de arquitectura:** Separar servicios requiere infraestructura nueva (orquestación, red, mensajería), lo cual está bloqueado hasta la sesión del comité del 15 de febrero de 2027. Migrar un código sin pruebas a microservicios solo distribuiría los mismos defectos en la red.

---

## 2. Priorización de Deuda Técnica (37 de 40 días-persona utilizados)

| Prioridad | ID       | Elemento                                                                 | Costo (días) | Justificación de Impacto y Riesgo                                                                                                                 | Métrica de Verificación (Q1 2027)                                                                             |
| --------- | -------- | ------------------------------------------------------------------------ | ------------ | ------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| **1**     | **DT-2** | Automatizar reliquidaciones en Cosecha con auditoría de usuario y motivo | **7**        | **Cumplimiento obligatorio:** Hallazgo de revisoría fiscal con plazo legal al **31 de marzo de 2027** y pérdida previa de \$14M.                  | **0** scripts SQL de reliquidación ejecutados en producción y **100 %** con traza de auditoría al 31/03/2027. |
| **2**     | **DT-1** | Interfaz/flujo controlado para carga y validación del precio del día     | **6**        | **Mayor impacto financiero:** Causó pérdidas de **\$86M** y 11 defectos de liquidación.                                                           | **0** liquidaciones con precio desactualizado y reducción de defectos de precio a **0** en Q1.                |
| **3**     | **DT-6** | Suite de pruebas unitarias para el motor de liquidación                  | **8**        | **Mayor fuente de defectos:** 0 % cobertura actual y 12 defectos en producción; protege el núcleo antes del pago inmediato.                       | Cobertura del módulo de liquidación **≥ 80 %** y **0** defectos recurrentes en liquidación.                   |
| **4**     | **DT-8** | Automatización de despliegue y migraciones SQL versionadas               | **14**       | **Estabilidad operativa:** 3 de 7 despliegues revertidos (43 %) y tiempo de entrega de 24 días. Permite desplegar el piloto sin errores manuales. | **0** despliegues revertidos por scripts omitidos y reducción del tiempo de entrega mediano a **≤ 10 días**.  |
| **5**     | **DT-7** | Índice compuesto por punto y fecha en reporte de compras                 | **2**        | **Quick-win de alto impacto:** Bajo costo (2 días) y resuelve p95 de 11 s y 6 errores por timeout en los puntos.                                  | Tiempo de respuesta del reporte **p95 ≤ 1,5 s** y **0** errores por tiempo agotado.                           |
| —         | —        | **Total planificado**                                                    | **37**       | **Reserva de contingencia:** 3 días-persona para imprevistos.                                                                                     | —                                                                                                             |

### Elementos pospuestos para Q2 2027 (fuera del tope de 40 días)
- **DT-5 (Lectura de báscula local, 10 días):** Requiere intervención física/hardware en los 22 puntos; se aborda tras estabilizar despliegues (DT-8).
- **DT-4 (Actualización de .NET 6 a .NET 8 LTS, 12 días):** Aunque está sin soporte, no ha generado incidentes; se planifica como primer proyecto de Q2 una vez el motor de liquidación tenga cobertura de pruebas (DT-6) para migrar con seguridad.
- **DT-3 (Microservicios, 90 días):** Descartado; se reevaluará solo si el monolito modularizado muestra límites reales de escalabilidad tras estabilizar la operación.
