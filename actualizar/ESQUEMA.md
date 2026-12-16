# Esquema común de un descuento

Cada fuente (fuentes/<fuente>.py) descarga los beneficios publicados y escribe
`datos/<fuente>.json` con esta forma:

```json
{
  "fuente": "bancochile",
  "nombre": "Banco de Chile",
  "actualizado": "2026-12-07T12:00:00",
  "items": [ { ...descuento... } ]
}
```

Cada descuento:

| campo        | tipo                 | notas |
|--------------|----------------------|-------|
| id           | str                  | único y estable dentro de la fuente (id del sitio o slug) |
| comercio     | str                  | nombre del comercio o marca ("Starbucks") |
| titulo       | str                  | texto corto ("30% dcto. en bebidas") |
| pct          | number o null        | % de descuento principal si se puede extraer |
| detalle      | str                  | descripción / condiciones (texto plano, máx. ~600 caracteres) |
| categoria    | str                  | una de: comida, vestuario, entretencion, viajes, belleza_salud, hogar, supermercado, tecnologia, auto, educacion, mascotas, servicios, otros |
| subcategoria | str                  | opcional, tal como la publica el sitio ("Restaurantes", "Cafeterías") |
| dias         | lista de int         | 1=lunes … 7=domingo. Lista vacía = todos los días |
| modalidad    | lista de str         | "presencial" y/o "online". Vacía si no se sabe |
| medio        | str                  | tarjeta / requisito ("Tarjetas de crédito", "Clientes Entel postpago") |
| tope         | str                  | opcional ("Tope $10.000 por transacción") |
| desde        | "AAAA-MM-DD" o null  | inicio de vigencia |
| hasta        | "AAAA-MM-DD" o null  | fin de vigencia |
| url          | str                  | link a la ficha del beneficio |
| imagen       | str                  | opcional, URL del logo |
| regiones     | lista de str         | opcional; vacía = nacional / no especificado |
| locales      | lista de {d, c, n?, ll?} | opcional; d = dirección, c = comuna, n = nombre del local, ll = [lat, lng] si la fuente ya trae coordenadas fijas (si no, geo.py las busca) |

Reglas:
- Script en Python 3 con `requests` (preferido: endpoints JSON públicos que usa el propio sitio).
  Playwright está instalado (usar `channel="chrome"`) solo si no hay otra forma.
- Sin claves ni datos personales. Timeout y User-Agent de navegador normal.
- Si falla, debe terminar con error claro (exit code ≠ 0) y NO sobrescribir el JSON anterior.
- Uso: `python fuentes/<fuente>.py` desde la carpeta `actualizar/`.
