#!/bin/bash
[[ $# -lt 4 ]] && { echo "Usage: $0 -i INPUT_FILE_PATH -o OUTPUT_FILE_PATH [-c CHANNEL_FILE_PATH] -m MAX_WORKERS -d DEBUG"; exit 1; }

debug=""

while getopts 'i:o:c::m::d' flag; do
  case "${flag}" in
    i) input_file="${OPTARG}" ;;
    o) output_file="${OPTARG}" ;;
    c) channel_path="${OPTARG}" ;;
    m) max_workers="${OPTARG}" ;;
    d) debug='-d' ;;
    *) print_usage
       exit 1 ;;
  esac
done


# Check to see if the channel file is specified and if it exists, add it to the docker command.
if [[ -n "$channel_path" ]]; then
  if [[ -f "$channel_path" ]]; then
      channel_cmd="-c /input/channels.txt"
      channel_vol="-v $channel_path:/input/channels.txt"
  else
      echo "Specified channel file does not exist."
      exit 1
  fi
fi

if [[ $max_workers ]]; then
    if [[ $max_workers -lt 1 ]]; then
        echo "Max workers must be greater than 0."
        exit 1
    fi
    max_workers_cmd="--max_workers $max_workers"

fi


# Check the that input file exists.
if [[ ! -f "$input_file" ]]; then
  echo "Input file does not exist"
  exit 1
fi

# Check that the output directory is writeable.
output_directory_path=$(dirname "$output_file")
echo $output_directory_path
output_file=$(basename "$output_file")

if [[ ! -w "$output_directory_path" ]]; then
  echo "Output directory is not writeable or does not exist."
  exit 3
fi




docker run --log-driver=none -a stdin -a stdout -a stderr --network host -v "$2":/input/input.tif -v "$output_directory_path":/output $channel_vol \
kingstonduo/ome-tif-converter:latest -i /input/input.tif -o /output/"$output_file" $max_workers_cmd $channel_cmd $debug
exit 0