# OME-TIFF Converter

Converts a `.tif` or `.svs` image into a **pyramidal OME-TIFF** and can write **channel names** into its metadata,
so viewers such as HistomicsUI/DSA, QuPath or Avivator show each channel by name.

The code is in [`omeTifConverter/`](omeTifConverter):

| File | Purpose |
|---|---|
| `ome_converter.py` | The converter |
| `Dockerfile` | Image with every dependency (see below) |
| `build.sh` | Builds the image as `kingstonduo/ome-tif-converter:latest` |
| `run.sh` | Checks the paths and runs the image with the right folders mounted |
| `requirements.txt` | Python packages used inside the image |
| `hipergator_convert.sbatch` | Template batch script for running the converter on UF HiPerGator (see below) |

An optional pre-processor in [`annotationPreprocessor/`](annotationPreprocessor) turns annotation outlines into mask
channels that the converter can take (see [Annotations to mask OME-TIFFs](#annotations-to-mask-ome-tiffs)). The converter
itself is not changed.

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

## Run on HPCC (Apptainer)

Instructions below follows the process adopted from University of FL supercomputer named HiperGator. 
HiPerGator does not allow Docker; it runs the same image with **Apptainer**.

**1. Get the image as an Apptainer file (once)**, on `/blue` (it is about 2.5 GB):

```bash
module load apptainer
apptainer pull ome-tif-converter.sif docker://kingstonduo/ome-tif-converter:1.4.2
```

**2. Convert with the batch script `hipergator_convert.sbatch`** (a template for UF HiPerGator). It requests a compute
node, runs the conversion there, and writes a log. Edit the 4 paths at the top of the script:

| Line | What to put |
|---|---|
| `SIF` | The `.sif` file from step 1 |
| `INPUT` | The image to convert (`.svs` / `.tif`) |
| `OUTPUT_DIR` | Folder for the OME-TIFF (created if missing); the output is named `<input name>-ome.tif` |
| `CHANNELS` | Optional channel file (`.csv`, see below); `""` = no channel names |

Then submit it and follow it:

```bash
sbatch hipergator_convert.sbatch          # prints: Submitted batch job <jobid>
squeue -u $USER                           # the job is listed while it is waiting or running
cat ome_convert_<jobid>.log               # progress, then "Finished with exit code 0" when done
```

The script requests 4 CPUs, 8 GB memory and 2 hours; for very large slides raise `--time`. To charge a specific group
allocation, uncomment the `--account` / `--qos` lines.

**Without the batch script:** in a session that is already on a compute node (e.g. a HiPerGator Jupyter or desktop
session), the same conversion can be run directly:

```bash
module load apptainer
apptainer run --pwd /usr/src/app \
  --bind /path/to/input_folder:/input \
  --bind /path/to/output_folder:/output \
  ome-tif-converter.sif \
  -i /input/image.svs -o /output/image-ome.tif [-c /input/channels.csv] --max_workers 4
```

`--pwd /usr/src/app` is required: the image starts the script as `./ome_converter.py`, and unlike Docker, Apptainer
otherwise starts in your current folder, where the script is not. `/output` (the bound output folder) is also where the
script keeps its temporary tiles while converting.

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
1,Nuclei
2,Membrane
3,"Marker A (clone X, indirect)"
4,Marker B
```

The order of the rows is the order of the channels in the image. Names containing commas must be in quotes.

## Annotations to mask OME-TIFFs

The converter names channels but cannot draw annotations. The pre-processor in
[`Annotation-Preprocessor/`](Annotation-Preprocessor) does that step before it:

| File | Purpose |
|---|---|
| `masks_prep.py` | Reads a slide and its annotations and writes the image for the converter plus the channel file |
| `hipergator_masks.sbatch` | Template batch script for UF HiPerGator: pre-processor, then the converter, then a check |
| `requirements.txt` | Python packages for `masks_prep.py` |

**What it makes from one slide + its annotations:**

| Output | Content |
|---|---|
| `<name>.segmentations.ome.tiff` | Channels `Red`, `Green`, `Blue` (the slide), then one mask channel per class, values 0 / 255 |

**Viewing:** open the output in [QuPath](https://qupath.github.io/) (File → Open). Every channel, including each mask,
shows by name and can be switched on and off. Both the combined and the separate output open this way. The output does
not yet display in the KPMP Spatial Viewer; support for it is in progress.

With `SEPARATE=yes` in the batch script (`--separate` for `masks_prep.py`) it makes two files of the same size instead:
`<name>.segmentations.ome.tiff` with the masks only, and `<name>(RGB).segmentations.ome.tiff` with the slide image.

The output is made smaller than the full slide (4x by default, `FACTOR` in the batch script) so it opens in
browser-based viewers, and it keeps the physical pixel size.

**Annotations:** a `.xml` or `.json` file in the DSA/HistomicsUI layout, i.e. a list of annotation layers, each with a
`name` and `elements` of `polyline` shapes with `points` (and optionally `holes`).

**Which classes become channels:** without a classes file, every annotation layer becomes one channel, in the file's
order, named after the layer. To fix the order (the same for every slide) or to combine layer names, give a classes file
in the same `Channel,Marker` format as the channel file, with an optional `Layers` column:

```
Channel,Marker,Layers
1,Glomerulus,
2,Tubule,
3,Artery,artery;arteries
```

`Marker` is the channel name. `Layers` lists the annotation layer names that count for it, separated by `;`; if empty,
the layer must be named like the `Marker`. Names are matched ignoring case. A class with no layer in the annotations
becomes an empty channel, and the script prints a line for it and for every layer it did not use.

**Set up once on HiPerGator** (a Python environment on `/blue`):

```bash
module load python
export PIP_CACHE_DIR=/blue/<group>/<gatorlink>/.pip_cache
python -m venv /blue/<group>/<gatorlink>/venvs/masks_prep
source /blue/<group>/<gatorlink>/venvs/masks_prep/bin/activate
pip install -r annotationPreprocessor/requirements.txt
deactivate
```

**Run:** set `SIF`, `VENV` and `PREP` at the top of `hipergator_masks.sbatch`, then

```bash
sbatch hipergator_masks.sbatch /path/to/slide.svs /path/to/annotations.json /path/to/output_folder [/path/to/classes.csv]
squeue -u $USER
cat masks_convert_<jobid>.log      # ends with "converter exit 0 0"
```

The log ends with a check of the output: shape, pyramid levels, number of channels and their names. The same check can
be run on any OME-TIFF with `python masks_prep.py --check file.ome.tiff`. Intermediate files stay in
`<output_folder>/prep` and can be deleted. The script requests 16 GB of memory; for very large slides raise `--mem`.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Done |
| 1 | Input file or channel file not found (also what Python returns if a conversion tool fails) |
| 3 | Output folder does not exist or is not writable |

Run with `-d` to see what each step does.

No images, channel files from real samples or outputs are stored in this repository.
