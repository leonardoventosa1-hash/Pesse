# Respaldos de Pesse con ejecución manual

## Operación prevista
- 03:00 Argentina (06:00 UTC), una ejecución diaria, sin solapamientos.
- Runner estándar de GitHub Actions, sujeto a verificar disponibilidad y cuotas gratuitas antes de habilitar.
- Solo rama principal revisada, ejecución manual de ensayo antes de añadir cron.
- Credenciales en entorno protegido del repositorio o ejecutor privado; nunca en código, PR, logs o artefactos.
- Clave age privada permanece fuera del ejecutor y de Drive; únicamente se configura el destinatario público age.
- Exportar roles, esquema y datos con Supabase CLI y descargar Storage por HTTPS desde el proyecto validado. Comprobar consistencia entre inventario y datos; si hay cambios concurrentes, repetir de forma controlada o advertir que no es una instantánea atómica.
- Verificar inventario, SQL y hashes; cifrar antes de transferir. No publicar artefactos de producción en GitHub.
- Subir directamente el archivo cifrado a una carpeta privada de Drive mediante autorización OAuth dedicada, limitada al alcance OAuth `drive.file` (archivos creados o autorizados expresamente para la aplicación). Confirmar tamaño, SHA-256 y destino. Si la API no devuelve hash, descargar y comprobarlo.
- Fallos: marcar ejecución fallida sin imprimir secretos, conservar copias anteriores, activar aviso al responsable tras validar notificaciones.
- Restaurar en entorno independiente, nunca producción. Primera restauración real obligatoria antes de activar recurrencia y limpieza.

## Retención
Planificador de solo lectura (scripts/backup-retention.py). Conserva siete días recientes, última copia por semana dentro de 35 días, última de cada uno de doce meses calendario y una por año. Conserva al menos dos copias verificadas. Si no hay copia reciente de máximo 36 horas, no propone eliminaciones. Los archivos desconocidos y no verificados quedan fuera. No implementa eliminación ni verifica por sí mismo los hashes: el futuro adaptador debe suministrar exclusivamente inventario de la carpeta y estado de verificación confiable. Revisar la propuesta antes de implementar envío a papelera; nunca borrar de forma permanente automáticamente.

## Activación pendiente
1. Generar par age poscuántico (age >= 1.3; se usa v1.4.0) en dispositivo confiable y proteger dos copias de la clave privada. Verificar cifrado y descifrado de un archivo ficticio antes de configurar únicamente el destinatario público.
2. Configurar acceso de exportación de Supabase y autorización OAuth de Drive; comprobar costos y cuotas.
3. Validar el acceso de lectura del inventario, la descarga autenticada y la subida a la carpeta de destino con una prueba autorizada. Revisar versiones y cuotas.
4. Probar con datos ficticios, después copia real cifrada y recuperación aislada.
5. Habilitar horario diario y alertas; habilitar retención por separado tras revisión.
6. Mantener segunda copia independiente y revisar cuota de Supabase (la descarga consume tráfico).

## Controles del primer ensayo real

El flujo solo admite ejecución manual en main. No tiene horario y conserva las copias anteriores.

1. Tras comprobar la sonda CHECK y las cuotas, abrir Settings → Environments → pesse-backup. Cambiar únicamente la variable PESSE_BACKUP_ENABLE a true. La validación ocurre dentro del trabajo para poder leer el valor del entorno.
2. En Actions → Pesse backup manual gate → Run workflow, elegir main y BACKUP. Aprobar el entorno si GitHub lo solicita. CHECK es la opción predeterminada y requiere que la variable esté en false.
3. Verificar que el trabajo backup finalice con verified-upload. Comparar el tamaño y la huella SHA-256 del archivo descargado de Drive con el resumen de Actions. Una sonda, un trabajo omitido o una ejecución sin ese comprobante no acreditan la copia.
4. Volver a dejar la variable en false tras el ensayo. Seguir la recuperación aislada antes de activar cualquier horario.

La copia incluye recovery.json con recuentos y definiciones de las políticas de Storage para cotejarlas al restaurar. Estas definiciones son referencias y no se aplican solas. La exportación exige que los bloques COPY de artículos, categorías, roles editoriales y usuarios coincidan con los recuentos. Se vuelven a consultar recuentos, políticas e inventario al final. Los cambios que conserven el número de filas pueden pasar inadvertidos. El verificador local comprueba también las huellas de los SQL y metadatos de las nuevas copias.

- Configurar las variables PESSE_SUPABASE_URL, PESSE_AGE_RECIPIENT y PESSE_DRIVE_FOLDER_ID (ID de la carpeta privada creada por la propia aplicación OAuth). No se usa un destino predeterminado; antes de leer Supabase se valida el ID, se renueva el token y se comprueba que Drive permita crear archivos en esa carpeta, que no esté compartida ni en la papelera. La clave privada de age permanece fuera de GitHub y de Drive. Guardarla en dos ubicaciones seguras y comprobar que se puede recuperar.
- Cargar exclusivamente como secretos del entorno PESSE_DB_PASSWORD (solo la contraseña actual de PostgreSQL, sin URL ni comillas; el runner construye en memoria la URI del Session pooler fijo del proyecto, puerto 5432, y codifica los caracteres especiales; el antiguo secreto PESSE_DB_URL ya no es usado por el workflow), PESSE_SUPABASE_SECRET_KEY (clave dedicada sb_secret_..., revocable de forma independiente; nunca la clave pública), PESSE_DRIVE_CLIENT_ID, PESSE_DRIVE_CLIENT_SECRET y PESSE_DRIVE_REFRESH_TOKEN. No pegarlos en el chat, en una incidencia ni en el código. Comprobar que OAuth puede escribir en la carpeta privada elegida. No solicitar el alcance global de Drive. La autorización definitiva usa modo Personal de Google, cuenta propietaria y alcance drive.file; no se debe usar el cliente externo de prueba de siete días. Verificar la renovación y el acceso a la carpeta después de cualquier cambio.
- La descarga usa Python estándar y psql en modo lectura. Para Storage, la clave moderna se envía exclusivamente en el encabezado apikey y no como JWT Bearer. No se cambia ni se revoca ninguna clave existente de la web. El verificador utiliza Node sin paquetes externos. No se instala la aplicación. El script local de Windows mantiene su procedimiento separado.
- La consulta de inventario lee los dos catálogos de Storage antes de exportar y al terminar la descarga. Se rechazan cambios, nombres duplicados o inseguros, objetos sin versión o tamaño, inventarios vacíos, más de 5000 archivos o más de 50 MB de contenido. El límite es por ejecución. El archivo cifrado también tiene un máximo de 50 MB. Estos controles no limitan el tráfico SQL ni los costos totales.
- Duración máxima de 15 minutos. Sin reintentos automáticos. Las exportaciones SQL independientes no constituyen una instantánea atómica. Elegir un horario sin edición.
- Comprobar la recepción de alertas y realizar la primera restauración independiente antes de programar el horario.

El registro de ejecución incluye fecha UTC, tamaño, huella y estado de subida verificada; no es una prueba de restauración. GitHub puede avisar fallos según las preferencias de notificación del responsable; validar entrega antes de activar. No enviar información sensible a correo.
## Prevalidación manual sin copia real

En Actions, desde main, ejecutar Pesse backup manual gate con CHECK y aprobar el entorno protegido pesse-backup. Mantener PESSE_BACKUP_ENABLE=false. Comprueba renovación OAuth, carpeta privada, inventario SQL de solo lectura, límite de Storage, metadatos de buckets y subida de un archivo ficticio cifrado con el destinatario público. No descarga objetos ni exporta la base, no crea artefactos de GitHub ni elimina archivos. El nombre y propiedad de la sonda son independientes de la retención. Descargar la sonda desde Drive y probar el descifrado local con age antes de planificar una copia real y su restauración aislada. Nunca colocar la clave privada en el ejecutor.

## Recuperación
1. Recuperar ZIP o bundle de código desde Drive; verificar SHA-256 del archivo contra el registro confiable y clonar bundle en directorio nuevo.
2. Descargar respaldo cifrado y verificar SHA-256; descifrar con age en dispositivo confiable, nunca en un runner público. Extraer en directorio aislado y ejecutar node scripts/verify-backup.mjs.
3. Crear entorno PostgreSQL/Supabase aislado y sin conexión a producción, previa revisión de costos. Aplicar roles, esquema y datos conforme a la guía oficial de Supabase; comprobar versiones, extensiones, permisos y tablas auth/storage. No asumir que una copia lógica es una instantánea consistente.
4. Restaurar bytes de Storage en buckets aislados; verificar recuento, hashes y permisos. Revisar referencias a URLs del proyecto antiguo, corregir exclusivamente en entorno de ensayo.
5. Configurar una copia de la web con variables del proyecto de ensayo y comprobar portada, notas, fotos, roles, borradores y login. Rotar credenciales cuando corresponda; registrar resultados antes de autorizar cualquier migración.
6. No cambiar alias/DNS ni restaurar sobre producción sin autorización separada. Limpiar copias descifradas y conservar registros de prueba sin datos privados.

## Ensayo integrado del ejecutor
El instalador comprueba las huellas SHA-256 de Supabase CLI v2.48.3 y del binario oficial age v1.4.0 (Linux amd64), instala PostgreSQL desde paquetes firmados de Ubuntu y exige la versión fijada de age y age-keygen. El ensayo verifica un destinatario híbrido poscuántico con una clave efímera. Revisar versiones y compatibilidad antes de producción.

El ensayo scripts/test-backup-postgres.sh inicia PostgreSQL temporal por socket local, sin conexión a Supabase. Genera esquema y datos con pg_dump y usa una definición de rol ficticia. Cifra con una clave age efímera, simula Drive y restaura en otra base del mismo clúster. Compara notas, autor, permisos, política RLS e imagen. No prueba el OAuth, la exportación de roles de Supabase ni la recuperación de datos reales. No publica artefactos.
