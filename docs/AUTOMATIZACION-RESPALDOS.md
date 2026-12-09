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

## Preparación adicional
El ejecutor manual tiene bloqueo literal false, sin cron. Requiere main, entorno protegido, confirmación BACKUP y autorización explícita. Antes de retirar el bloqueo: instalar herramientas de versiones verificadas, generar y revisar lockfile, verificar cuotas y permisos, separar las credenciales de los jobs de instalación, realizar pruebas con datos ficticios. No compartir secretos con PR ni con scripts no revisados.
El tamaño máximo inicial del archivo cifrado es 50 MB y el job dura como máximo 15 minutos. El límite del archivo NO limita el tráfico de exportación: antes de activarlo comprobar presupuesto real de Supabase, estimar tamaños de Storage y PostgreSQL, verificar límites de facturación del proveedor y configurar un límite de descarga durante la exportación. Sin reintentos automáticos ni ejecuciones concurrentes. El runner actual no instala age/Supabase CLI: el paso de requisitos falla si faltan, hasta preparar una instalación fijada y verificada.
El registro de ejecución incluye fecha UTC, tamaño, huella y estado de subida verificada; no es una prueba de restauración. GitHub puede avisar fallos según las preferencias de notificación del responsable; validar entrega antes de activar. No enviar información sensible a correo.
## Recuperación
1. Recuperar ZIP o bundle de código desde Drive; verificar SHA-256 del archivo contra el registro confiable y clonar bundle en directorio nuevo.
2. Descargar respaldo cifrado y verificar SHA-256; descifrar con age en dispositivo confiable, nunca en un runner público. Extraer en directorio aislado y ejecutar node scripts/verify-backup.mjs.
3. Crear entorno PostgreSQL/Supabase aislado y sin conexión a producción, previa revisión de costos. Aplicar roles, esquema y datos conforme a la guía oficial de Supabase; comprobar versiones, extensiones, permisos y tablas auth/storage. No asumir que una copia lógica es una instantánea consistente.
4. Restaurar bytes de Storage en buckets aislados; verificar recuento, hashes y permisos. Revisar referencias a URLs del proyecto antiguo, corregir exclusivamente en entorno de ensayo.
5. Configurar una copia de la web con variables del proyecto de ensayo y comprobar portada, notas, fotos, roles, borradores y login. Rotar credenciales cuando corresponda; registrar resultados antes de autorizar cualquier migración.
6. No cambiar alias/DNS ni restaurar sobre producción sin autorización separada. Limpiar copias descifradas y conservar registros de prueba sin datos privados.

## Ensayo integrado del ejecutor
Instalador en scripts/install-backup-tools.sh: Supabase CLI v2.48.3 con hash publicado y comprobado, age y cliente PostgreSQL desde paquetes firmados de Ubuntu, herramientas del runner comprobadas. La versión CLI es una versión candidata de ensayo, no una aprobación de seguridad ni compatibilidad productiva. El ensayo usa SQLite real, archivos ficticios, age real y transporte Drive simulado; no equivale a restaurar PostgreSQL/Supabase ni a probar OAuth real. No se publican artefactos ni claves. La instalación de dependencias npm con lockfile, versiones de herramientas del sistema fijadas, revisión de compatibilidad CLI y presupuesto de tráfico siguen siendo requisitos antes de desbloquear producción.
