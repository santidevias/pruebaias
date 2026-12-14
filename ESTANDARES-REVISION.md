# Estándares de Revisión de Código y Pruebas — Equipo Cosecha

Estos estándares responden directamente a las métricas actuales del equipo (PRs con mediana de 580 líneas y 27 % > 1.500; 3,1 días hasta primera revisión; 36 % aprobadas sin comentarios; 52 defectos en producción con 10 reincidencias; 3 de 7 despliegues revertidos; 17 % de cobertura total).

## 1. Reglas para Solicitudes de Cambio (Pull Requests)
- **Tamaño máximo:** 400 líneas modificadas (excluyendo archivos generados). Todo cambio mayor debe dividirse en entregas incrementales.
- **Tiempo de primera revisión:** Máximo 24 horas hábiles. Los desarrolladores senior reservan 45 minutos diarios para revisiones.
- **Criterio de rechazo automático (Checklist previo):**
  - El PR no tiene descripción clara ni enlace a la tarea.
  - Falla la compilación o alguna prueba automatizada.
  - Incluye cambios manuales de base de datos fuera de la carpeta de migraciones versionadas.
  - Expone credenciales, números de cuenta o documentos de identidad sin enmascarar en logs o respuestas.
  - Modifica lógica de negocio sin pruebas unitarias asociadas.

## 2. Matriz de Aprobación por Módulo y Riesgo
Dado el equipo actual (2 desarrolladores senior > 5 años, 2 junior < 2 años, 1 QA, 0.5 DBA):

| Tipo de Cambio                               | Aprobadores Obligatorios                             | Regla Específica                                                                                           |
| -------------------------------------------- | ---------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| **Liquidación, precios, embargos y pagos**   | **2 aprobadores:** 1 Dev Senior + (otro Senior o QA) | Prohibido aprobar sin comentarios verificando casos borde y cálculo de redondeo.                           |
| **Scripts y migraciones de Base de Datos**   | **2 aprobadores:** 1 Dev Senior + **DBA**            | Debe incluir script de reversión (*rollback*) probado y creación de índices si hay nuevas consultas.       |
| **Integraciones externas (Cartera / Banco)** | **2 aprobadores:** 1 Dev Senior + Líder Técnico      | Verificar manejo de timeouts, límites de velocidad y ausencia de llamadas duplicadas.                      |
| **Interfaz, reportes y cambios menores**     | **1 aprobador:** 1 Dev Senior                        | Un desarrollador junior puede participar como primer revisor, pero el *merge* requiere firma de un Senior. |

## 3. Estándares de Pruebas por Tipo de Cambio
- **Lógica de negocio (Liquidación, deducciones, reglas de pago):** Pruebas unitarias obligatorias cubriendo camino feliz, valores límite (ej. tope 30 % crédito, embargos previos a firma, saldo cero) y casos que causaron defectos previos (0 reincidencias). Cobertura mínima exigida en código nuevo: **80 %**.
- **Integraciones (Cartera y Banco Cordillera):** Pruebas de integración con dobles (*mocks*) simulando tiempos de espera agotados (30 s), errores HTTP y respuestas `RECHAZADA`.
- **Base de datos y consultas de reporte:** Prueba de ejecución del script de migración y verificación de plan de ejecución (*execution plan*) con el DBA cuando se filtren tablas históricas.
- **Flujo extremo a extremo (Tableta -> Cierre -> Pago):** Prueba funcional automatizada ejecutada por QA antes de cada ventana mensual de despliegue.
