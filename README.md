# OME-TIFF Converter

Converts microscopy images (`.tif`, `.svs`) into pyramidal **OME-TIFF** files, optionally with named channels
(e.g. for multiplex immunofluorescence), using Bio-Formats tools in a Docker container.

| Folder | What it is |
|---|---|
| [`omeTifConverter`](omeTifConverter) | The converter: Python script, Dockerfile and helper scripts. Build and usage instructions are in its README |

Quick start:

```bash
cd omeTifConverter
sh build.sh                                                        # build the Docker image once
sh ./run.sh -i /path/to/image.tif -o /path/to/output/image-ome.tif -c /path/to/channels.csv
```

No images, channel files from real samples or outputs are stored in this repository.
