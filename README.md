# Inventario Sagrivet

Aplicación web en Flask para gestionar inventario con más de 200 productos, cada uno con múltiples lotes y fecha de vencimiento.

## Funcionalidades

- Catálogo inicial de **250 productos** (seed automático).
- Cada producto tiene múltiples lotes con:
  - código de lote,
  - cantidad,
  - fecha de vencimiento.
- Panel con métricas de inventario:
  - total de productos,
  - total de lotes,
  - unidades totales,
  - lotes vencidos,
  - lotes próximos a vencer (30 días).
- Búsqueda por SKU o nombre y paginación.

## Requisitos

- Python 3.10+

## Ejecución

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Abrir en navegador:

- http://localhost:5000

## Rutas principales

- `/` panel principal.
- `/products/<id>` detalle de producto y lotes.
- `/init` inicializa base de datos y seed (si está vacía).
