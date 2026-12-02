# OME-TIFF Converter

Converts a `.tif` or `.svs` image into a **pyramidal OME-TIFF** and can write **channel names** (e.g. `DAPI`, `CD45`, `CD3`)
into its metadata, so viewers such as HistomicsUI/DSA, QuPath or Avivator show each channel by name.

The code is in [`omeTifConverter/`](omeTifConverter):

| File | Purpose |
|---|---|
| `ome_converter.py` | The converter |
| `Dockerfile` | Image with every dependency (see below) |
| `build.sh` | Builds the image as `kingstonduo/ome-tif-converter:latest` |
| `run.sh` | Checks the paths and runs the image with the right folders mounted |
| `requirements.txt` | Python packages used inside the image |

## How it works

`ome_converter.py` runs three steps:

1. **`bioformats2raw`** reads the input image and writes it as temporary tiles in `/output/processing`.
2. **`raw2ometiff`** builds the pyramidal OME-TIFF from those tiles; the tiles are then deleted.
3. If a channel file is given: **`tiffcomment`** extracts the OME-XML metadata, **`xmlstarlet`** writes the channel names
   into it, and `tiffcomment` puts it back into the file.

### Dependencies

The converter needs specific tools, which is why it ships as a Docker image. The `Dockerfile` installs:

| Dependency | Source in the `Dockerfile` |
|---|---|
| Python 3 + `tifffile`, `pandas`, `pyarrow` | `python:3` base image + `requirements.txt` |
| `bioformats2raw`, `raw2ometiff` (Java) | conda, channel `ome` |
| `tiffcomment` (Bio-Formats `bftools`) | conda, channel `bioconda` |
| `xmlstarlet` | apt |

The script always writes its temporary tiles to **`/output/processing`**, so `/output` must exist and be writable. Inside the
container, `/output` is the output folder you mount. **Use the container (Docker, or Apptainer on HiPerGator) to run it.**

## Run with Docker

On a computer with Docker.

**1. Build the image** (once, and again after any change to the code):

```bash
cd omeTifConverter
sh build.sh
```

**2. Convert**, either with the helper script:

```bash
sh ./run.sh -i /path/to/image.svs -o /path/to/output/image-ome.tif [-c /path/to/channels.csv] [-m 4] [-d]
```

| Option | Required | Meaning |
|---|---|---|
| `-i` | yes | Input image. **Give `-i` as the first option**: `run.sh` mounts its second argument as the input |
| `-o` | yes | Output **file** (full path and name). Its folder must already exist and be writable |
| `-c` | no | Channel file (see below) |
| `-m` | no | Number of worker threads for `bioformats2raw` (≥ 1). If not given, `bioformats2raw` uses its own default |
| `-d` | no | Debug messages |

or with Docker directly:

```bash
docker run \
  -v /path/to/image.svs:/input/input.svs \
  -v /path/to/output:/output \
  -v /path/to/channels.csv:/input/channels.txt \
  kingstonduo/ome-tif-converter:latest \
  -i /input/input.svs -o /output/image-ome.tif -c /input/channels.txt --max_workers 4
```

Script options inside the image: `-i/--input_file`, `-o/--output_file` (a file in `/output`), `-c/--channel_file`,
`--max_workers`, `-d/--debug`. (`-m` exists only in `run.sh`.)

## Run on HiPerGator (Apptainer)

HiPerGator does not allow Docker; it runs the same image with **Apptainer**.

**1. Get the image as an Apptainer file (once).** HiPerGator cannot build Docker images, so build it where Docker is
available and copy it over:

```bash
# on a computer with Docker, in omeTifConverter/
sh build.sh
docker save kingstonduo/ome-tif-converter:latest -o ome-tif-converter.tar
# copy ome-tif-converter.tar to /blue/<group>/<gatorlink>/ on HiPerGator, then on HiPerGator:
module load apptainer
apptainer build ome-tif-converter.sif docker-archive://ome-tif-converter.tar
```

(If the image is published on Docker Hub, `apptainer pull ome-tif-converter.sif docker://kingstonduo/ome-tif-converter:<tag>`
does the same in one step.)

**2. Convert** inside a job (not on a login node), with the input and output folders bound to `/input` and `/output`:

```bash
module load apptainer
apptainer run \
  --bind /path/to/input_folder:/input \
  --bind /path/to/output_folder:/output \
  ome-tif-converter.sif \
  -i /input/image.svs -o /output/image-ome.tif [-c /input/channels.csv] --max_workers 4
```

Keep images, outputs and the `.sif` file on `/blue`, not in your home folder.

## Check the result

The image contains `tifffile`, so the output can be checked with it:

```bash
apptainer exec --bind /path/to/output_folder:/output ome-tif-converter.sif python -c \
  "import tifffile,re; t=tifffile.TiffFile('/output/image-ome.tif'); s=t.series[0]; \
   print('shape', s.shape, '| pyramid levels', len(s.levels), '| channels', re.findall(r'Channel [^>]*?Name=\"([^\"]+)\"', t.ome_metadata))"
```

(With Docker: `docker run --entrypoint python -v /path/to/output_folder:/output kingstonduo/ome-tif-converter:latest -c "..."`.)
You should see the image size, several pyramid levels for a whole-slide image, and your channel names if a channel file
was used.

## Channel file

A comma-separated file, one row per channel, in channel order. **The first row is always read as a header.**
Names are taken from a column called `Marker`, else from a column called `Label`, else from the 2nd column.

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
| 1 | Input file or channel file not found (also what Python returns if a conversion tool fails) |
| 3 | Output folder does not exist or is not writable |

Run with `-d` to see what each step does.

No images, channel files from real samples or outputs are stored in this repository.
