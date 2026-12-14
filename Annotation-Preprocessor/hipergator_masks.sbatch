#!/bin/bash
# =====================================================================================================
# TEMPLATE FOR UF HIPERGATOR (SLURM + Apptainer). Other clusters need different module names,
# partitions and paths.
#
# Turns ONE slide + its annotation file (.xml or .json) into an OME-TIFF with the unchanged converter:
#   <name>.segmentations.ome.tiff   channels Red, Green, Blue (the slide), then one mask per class (0/255)
# With SEPARATE=yes it makes two files of the same size instead:
#   <name>.segmentations.ome.tiff        the masks only
#   <name>(RGB).segmentations.ome.tiff   the slide image
#   1. Pull the converter image once and make the Python environment once (see README).
#   2. Set SIF, VENV and PREP below once (keep everything on /blue, not in your home folder).
#   3. Submit:     sbatch hipergator_masks.sbatch SLIDE.svs ANNOTATIONS.xml|.json OUTPUT_DIR [CLASSES.csv]
#                  CLASSES.csv sets the channel order (see README); without it every annotation layer becomes a channel.
#   4. Follow it:  squeue -u $USER      and the log file masks_convert_<jobid>.log
# =====================================================================================================
#SBATCH --job-name=masks_convert
#SBATCH --cpus-per-task=4
#SBATCH --mem=16gb
#SBATCH --time=02:00:00
#SBATCH --output=masks_convert_%j.log
##SBATCH --account=<group>             # uncomment to charge a specific group allocation
##SBATCH --qos=<group>                 # uncomment to use that group's QOS

# ------------------------------------------------------------------------------- edit these once
SIF=/blue/<group>/<gatorlink>/ome-tif-converter.sif         # the pulled converter image
VENV=/blue/<group>/<gatorlink>/venvs/masks_prep               # Python environment from the README
PREP=/blue/<group>/<gatorlink>/annotationPreprocessor/masks_prep.py
FACTOR=4                                                      # how many times smaller than the full slide
SEPARATE=no                                                   # yes = slide and masks as two files
# --------------------------------------------------------------------------------------------------
if [ $# -lt 3 ]; then
  echo "Usage: sbatch hipergator_masks.sbatch SLIDE.svs ANNOTATIONS.xml|.json OUTPUT_DIR [CLASSES.csv]"; exit 2
fi
SVS=$(realpath "$1")
XML=$(realpath "$2")
OUTPUT_DIR=$(realpath -m "$3")
CLASSES=${4:+$(realpath "$4")}                           # optional channel order
CLASS_ARGS=()
[ -n "$CLASSES" ] && CLASS_ARGS=(--classes "$CLASSES")
[ "$SEPARATE" = yes ] && CLASS_ARGS+=(--separate)
for f in "$SVS" "$XML" ${CLASSES:+"$CLASSES"}; do [ -f "$f" ] || { echo "File not found: $f"; exit 1; }; done

module load apptainer
source "$VENV/bin/activate"
NAME=$(basename "${SVS%.*}")
WORK="$OUTPUT_DIR/prep"
mkdir -p "$WORK"
start=$(date +%s)

echo "=== Step 1: slide + masks, $FACTOR x smaller ($(date), $(hostname))"
python "$PREP" --svs "$SVS" --xml "$XML" --out "$WORK" --factor "$FACTOR" "${CLASS_ARGS[@]}" || exit 1

run_converter () {   # $1 = input file in $WORK, $2 = output file name, $3 = channel file in $WORK (optional)
  extra=()
  [ -n "$3" ] && extra=(-c "/input/$3")
  # --pwd /usr/src/app is required: the image starts ./ome_converter.py from that folder
  apptainer run --pwd /usr/src/app \
    --bind "$WORK":/input --bind "$OUTPUT_DIR":/output "$SIF" \
    -i "/input/$1" -o "/output/$2" "${extra[@]}" \
    --max_workers "$SLURM_CPUS_PER_TASK" -d
}

if [ "$SEPARATE" = yes ]; then
  echo "=== Step 2a: convert masks"
  run_converter "${NAME}_masks.ome.tif" "${NAME}.segmentations.ome.tiff" "${NAME}_channels.csv"
  c1=$?
  echo "=== Step 2b: convert RGB"
  run_converter "${NAME}_rgb.ome.tif" "${NAME}(RGB).segmentations.ome.tiff"
  c2=$?
  CHECK=("$OUTPUT_DIR/${NAME}.segmentations.ome.tiff" "$OUTPUT_DIR/${NAME}(RGB).segmentations.ome.tiff")
else
  echo "=== Step 2: convert slide + masks"
  run_converter "${NAME}_combined.ome.tif" "${NAME}.segmentations.ome.tiff" "${NAME}_channels.csv"
  c1=$?; c2=0
  CHECK=("$OUTPUT_DIR/${NAME}.segmentations.ome.tiff")
fi

echo "=== Step 3: check"
python "$PREP" --check "${CHECK[@]}"
echo "Finished: converter exit $c1 $c2, after $(( ($(date +%s) - start) / 60 )) min"
[ $c1 -eq 0 ] && [ $c2 -eq 0 ]
