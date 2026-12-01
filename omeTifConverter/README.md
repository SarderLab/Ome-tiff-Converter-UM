# omeTifConverter

Converts a `.tif` or `.svs` image into a **pyramidal OME-TIFF** and can write **channel names** (e.g. `DAPI`, `CD45`, `CD3`) into
its metadata, so viewers such as HistomicsUI/DSA, QuPath or Avivator show each channel by name.

## How it works

`ome_converter.py` runs three steps:

1. **`bioformats2raw`** reads the input image and writes it as temporary tiles.
2. **`raw2ometiff`** builds the pyramidal OME-TIFF from those tiles; the tiles are then deleted.
3. If a channel file is given: **`tiffcomment`** extracts the OME-XML metadata, **`xmlstarlet`** writes the channel names
   into it, and `tiffcomment` puts it back into the file.

These tools need Java and are installed in the Docker image, so **Docker is the intended way to run it**.

| File | Purpose |
|---|---|
| `ome_converter.py` | The converter |
| `Dockerfile` | Image with Python, `bioformats2raw`, `raw2ometiff`, `bftools` (`tiffcomment`) and `xmlstarlet` |
| `build.sh` | Builds the image as `kingstonduo/ome-tif-converter:latest` |
| `run.sh` | Checks the paths and runs the image with the right folders mounted |
| `requirements.txt` | Python packages for the image |

## 1. Build the image

Once, and again after any change to the code:

```bash
sh build.sh
```

## 2. Run

### With `run.sh` (easiest)

```bash
sh ./run.sh -i /path/to/image.tif -o /path/to/output/image-ome.tif [-c /path/to/channels.csv] [-m 4] [-d]
```

| Option | Required | Meaning |
|---|---|---|
| `-i` | yes | Input image. **Give `-i` as the first option**: `run.sh` mounts its second argument as the input |
| `-o` | yes | Output **file** (full path and name). Its folder must already exist and be writable |
| `-c` | no | Channel file (see below) |
| `-m` | no | Number of worker threads for `bioformats2raw` (must be ≥ 1). If not given, `bioformats2raw` uses its own default |
| `-d` | no | Debug messages |

### With Docker directly

Mount the input file, the output folder and (optionally) the channel file into the container:

```bash
docker run \
  -v /path/to/image.tif:/input/input.tif \
  -v /path/to/output:/output \
  -v /path/to/channels.csv:/input/channels.txt \
  kingstonduo/ome-tif-converter:latest \
  -i /input/input.tif -o /output/image-ome.tif -c /input/channels.txt --max_workers 4
```

Script options inside the container: `-i/--input_file`, `-o/--output_file`, `-c/--channel_file`, `--max_workers`, `-d/--debug`.
(`-m` exists only in `run.sh`.)

### Without Docker

Only if `bioformats2raw`, `raw2ometiff`, `tiffcomment` and `xmlstarlet` are installed and on the `PATH`
(`pip install -r requirements.txt` for the Python part):

```bash
python3 ome_converter.py -i /path/to/image.tif -o /path/to/output/image-ome.tif [-c channels.csv] [--max_workers 4]
```

The script writes its temporary tiles to **`/output/processing`** (a path inside the Docker image), so outside Docker that
folder must exist and be writable.

## Channel file

A comma-separated file, one row per channel, in channel order. **The first row is always read as a header.**
The names are taken from a column called `Marker`, else from a column called `Label`, else from the 2nd column.

```
Channel,Marker
0,DAPI
1,Phalloidin
2,Sheep anti-THP (Uromodulin)
3,"Mouse anti-AQP1 (Aquaporin-1, indirect)"
4,Goat anti-CD206 (indirect)
5,Mouse anti-CD45
6,Mouse anti-CD3
```

Names containing commas must be in quotes.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Done |
| 1 | Input file or channel file not found (also the code Python returns if a conversion tool fails with an error) |
| 3 | Output folder does not exist or is not writable |

Run with `-d` to see what each step does.
