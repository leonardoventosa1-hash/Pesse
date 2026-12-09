# Automatización de respaldos — propuesta desactivada

## Operación prevista
- 03:00 Argentina (06:00 UTC), una ejecución diaria, sin solapamientos.
- Runner estándar de GitHub Actions, sujeto a verificar disponibilidad y cuotas gratuitas antes de habilitar.
- Solo rama principal revisada, ejecución manual de ensayo antes de añadir cron.
- Credenciales en entorno protegido del repositorio o ejecutor privado; nunca en código, PR, logs o artefactos.
- Clave age privada permanece fuera del ejecutor y de Drive; únicamente se configura el destinatario público age.
- Exportar roles, esquema y datos con Supabase CLI y descargar Storage utilizando las herramientas existentes. Comprobar consistencia entre inventario y datos; si hay cambios concurrentes, repetir de forma controlada o advertir que no es una instantánea atómica.
- Verificar inventario, SQL y hashes; cifrar antes de transferir. No publicar artefactos de producción en GitHub.
- Subir directamente el archivo cifrado a una carpeta privada de Drive mediante autorización OAuth dedicada, limitada a los archivos de respaldo cuando sea posible. Confirmar tamaño, SHA-256 y destino. Si la API no devuelve hash, descargar y comprobarlo.
- Fallos: marcar ejecución fallida sin imprimir secretos, conservar copias anteriores, activar aviso al responsable tras validar notificaciones.
- Restaurar en entorno independiente, nunca producción. Primera restauración real obligatoria antes de activar recurrencia y limpieza.

## Retención
Planificador de solo lectura (scripts/backup-retention.py). Conserva siete días recientes, última copia por semana dentro de 35 días, última de cada uno de doce meses calendario y una por año. Conserva al menos dos copias verificadas. Si no hay copia reciente de máximo 36 horas, no propone eliminaciones. Los archivos desconocidos y no verificados quedan fuera. No implementa eliminación ni verifica por sí mismo los hashes: el futuro adaptador debe suministrar exclusivamente inventario de la carpeta y estado de verificación confiable. Revisar la propuesta antes de implementar envío a papelera; nunca borrar de forma permanente automáticamente.

## Activación pendiente
1. Generar par age en dispositivo confiable y proteger dos copias de la clave privada.
2. Configurar acceso de exportación de Supabase y autorización OAuth de Drive; comprobar costos y cuotas.
3. Implementar adaptador de transferencia directa y ejecución de exportación en runner, fijar versiones de dependencias.
4. Probar con datos ficticios, después copia real cifrada y recuperación aislada.
5. Habilitar horario diario y alertas; habilitar retención por separado tras revisión.
6. Mantener segunda copia independiente y revisar cuota de Supabase (la descarga consume tráfico).

Este PR contiene únicamente planificador de retención en modo simulación, pruebas y documentación. No contiene un cron activo ni credenciales, ni realiza exportaciones de producción, escrituras en Drive o eliminación.
