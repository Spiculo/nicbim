# Manufacturer packages (W13.5)

A manufacturer package is one JSON file with a manifest and a list of `.nicobj` object definitions.
It gives a content team one file to hand over and gives the library one checklist to run before the
objects are added.

## Format

The file is a JSON object:

```json
{
  "format": "kimbim-package/1",
  "manufacturer": "Acme Furniture",
  "product": "Office seating",
  "version": "2026.1",
  "licence": "CC-BY-4.0",
  "source": "https://example.com/acme/seating",
  "objects": [
    {
      "format": "kimbim-object/1",
      "id": "acme_task_chair",
      "name": {"en": "Acme task chair", "es": "Silla de trabajo Acme"},
      "category": "furniture",
      "ifc": {"IFC4": ["IfcFurniture", "CHAIR", "IfcFurnitureType"]},
      "params": [],
      "materials": {},
      "parts": [],
      "components": {},
      "symbol": []
    }
  ]
}
```

- `format` is `kimbim-package/1`.
- `manufacturer`, `product`, `version` and `licence` are required, non-empty text.
- `source` is optional and names the product page or the file the objects came from.
- `objects` holds one or more `kimbim-object/1` definitions. Each object follows
  [the object format](16-parametric-objects.md) and builds at its default values.

## QA checklist

`check_package` validates a file before anything is written:

1. The file is JSON and the manifest format is `kimbim-package/1`.
2. The manufacturer, product, version and licence are present.
3. There is at least one object.
4. Every object loads with the library's own checks, including its default shape.
5. Object ids are unique inside the package.
6. Missing plan symbols and material slots are warnings, not errors.

The report lists the manifest fields, the object count and ids, and every error and warning.

## Import

`import_package` runs the same checks, then writes each object as `<id>.nicobj` into the selected
library folder (the active office folder by default). The active office library reloads after the
write. An identical file is skipped; a different object with an existing id is refused so the
package cannot overwrite a library object silently.

## Content packs in the project

`library.install_pack` imports the package and records it in the project's `content_packs` table:
manufacturer, product, version, licence, source, library folder and object ids. `library.content_packs`
lists the registered packs; `library.remove_pack` unregisters one without deleting the `.nicobj` files.
This keeps the licence and provenance with the project and makes content configurable per project.

## Commands

```sh
kimbim library check-package acme-seating.json
kimbim library import-package acme-seating.json --folder ./library
kimbim library install-pack acme-seating.json --folder ./library
kimbim library content-packs
kimbim library remove-pack acme-seating.json
```

The agent tools are `library.check_package`, `library.import_package`, `library.install_pack`,
`library.content_packs` and `library.remove_pack`.
