#!/bin/bash
# =====================================================================================================
# TEMPLATE FOR UF HIPERGATOR (SLURM + Apptainer). Other clusters need different module names,
# partitions and paths.
#
# Converts ONE image to OME-TIFF on a compute node with the converter image, run through Apptainer.
#   1. Pull the image once (see README):  apptainer pull ome-tif-converter.sif docker://kingstonduo/ome-tif-converter:1.4.2
#   2. Edit the 4 paths below (keep everything on /blue, not in your home folder).
#   3. Submit:                            sbatch hipergator_convert.sbatch
#   4. Follow it:                         squeue -u $USER      and the log file ome_convert_<jobid>.log
#
# Resources measured on HiPerGator with 4 CPUs: peak memory ~5.3 GB for any slide size;
# a 12 MB .svs took 36 s, a 98 MB .svs took 5.5 min. The output is ~35-40x larger than an .svs input.
# =====================================================================================================
#SBATCH --job-name=ome_convert
#SBATCH --cpus-per-task=4
#SBATCH --mem=8gb
#SBATCH --time=02:00:00
#SBATCH --output=ome_convert_%j.log
##SBATCH --account=<group>             # uncomment to charge a specific group allocation
##SBATCH --qos=<group>                 # uncomment to use that group's QOS

# ------------------------------------------------------------------------------- edit these 4 lines
SIF=/blue/<group>/<gatorlink>/ome-tif-converter.sif     # the pulled image
INPUT=/blue/<group>/<gatorlink>/slides/image.svs          # the image to convert
OUTPUT_DIR=/blue/<group>/<gatorlink>/ome_tiff             # where the OME-TIFF goes (created if missing)
CHANNELS=""                                               # optional channel file (.csv), "" = none
# --------------------------------------------------------------------------------------------------

module load apptainer
mkdir -p "$OUTPUT_DIR"

NAME=$(basename "${INPUT%.*}")
OUT_NAME="$NAME-ome.tif"
CHANNEL_ARGS=()
CHANNEL_BIND=()
if [ -n "$CHANNELS" ]; then
  CHANNEL_BIND=(--bind "$CHANNELS:/channels/channels.csv")
  CHANNEL_ARGS=(-c /channels/channels.csv)
fi

echo "Converting $INPUT -> $OUTPUT_DIR/$OUT_NAME on $(hostname) with $SLURM_CPUS_PER_TASK CPUs, started $(date)"
start=$(date +%s)

# --pwd /usr/src/app is required: the image starts ./ome_converter.py from that folder
apptainer run --pwd /usr/src/app \
  --bind "$(dirname "$INPUT")":/input \
  --bind "$OUTPUT_DIR":/output \
  "${CHANNEL_BIND[@]}" \
  "$SIF" \
  -i "/input/$(basename "$INPUT")" -o "/output/$OUT_NAME" "${CHANNEL_ARGS[@]}" \
  --max_workers "$SLURM_CPUS_PER_TASK" -d
code=$?

echo "Finished with exit code $code after $(( ($(date +%s) - start) / 60 )) min: $OUTPUT_DIR/$OUT_NAME"
exit $code
