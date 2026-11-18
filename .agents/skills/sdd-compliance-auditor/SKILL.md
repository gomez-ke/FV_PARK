---
name: sdd-compliance-auditor
description: Auditoría de cumplimiento SDD (Spec-Driven Development), trazabilidad RF por RF en pytest, verificación de datos reales en data/ y control del límite de 50 líneas en MEMORY.md.
---

# Skill: Auditor de Cumplimiento SDD (`sdd-compliance-auditor`)

## Cuándo usar esta Skill
Activar al cierre de cada especificación (`SPEC-XX`) por parte del agente `reviewer` o mediante tests automatizados para comprobar:
1. Que `MEMORY.md` tiene $\le 50$ líneas.
2. Que todos los requisitos funcionales (`RF-XX`) de la Spec activa tienen su test de aceptación pasando en `pytest`.
3. Que todos los datos numéricos provienen de archivos verificados en `data/processed/`.
4. Que existe el informe resumen didáctico de la fase en `reports/0X_informe_faseX.md` con lenguaje claro y trazabilidad exacta a `data/processed/`.
