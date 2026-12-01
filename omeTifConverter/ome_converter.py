import argparse
import subprocess
from enum import Enum
import uuid
import pandas as pd
import os
import sys


class ResultCode(Enum):
    SUCCESS = 0
    NO_INPUT = 1
    BAD_INPUT = 2
    CANT_CREATE_OUTPUT = 3


debug = False


def print_result(result):
    if debug and result.stdout:
        print(result.stdout + "\n" + result.stderr)


class TiffProcessor:
    def __init__(self, input_file: str, output_file: str, channel_file: str = None, debug: bool = False, max_workers: int = None):
        self.max_workers = max_workers
        self.debug = debug in [True, "True", "true", "1"]  # handle argparse string/bool
        self.log(f"Initializing TiffProcessor with input_file={input_file}, output_file={output_file}, channel_file={channel_file}, debug={self.debug}")

        if os.path.isfile(input_file):
            self.input_file = input_file
            self.input_file_size = os.path.getsize(self.input_file)
            self.log(f"Input file exists: {self.input_file} (size: {self.input_file_size} bytes)")
        else:
            self.log("The input file doesn't exist.")
            print("The input file doesn't exist.")
            sys.exit(ResultCode.NO_INPUT.value)

        self.output_dir = os.path.dirname(output_file)
        if os.path.exists(self.output_dir) and os.access(self.output_dir, os.W_OK):
            self.output_file = output_file
            self.log(f"Output directory exists and is writable: {self.output_dir}")
        else:
            self.log("Cannot write the output file.")
            print("Cannot write the output file.")
            sys.exit(ResultCode.CANT_CREATE_OUTPUT.value)

        self.channel_file = channel_file
        if channel_file and not os.path.isfile(channel_file):
            self.log("The specified channel file doesn't exist.")
            print("The specified channel file doesn't exist. ")
            sys.exit(ResultCode.NO_INPUT.value)
        
        if self.debug:
            self.log("debug output enabled.")

    def log(self, message):
        if self.debug:
            print(f"[DEBUG] {message}")

    def edit_xml_channel(self, xml_file: str, channel_name: str, channel_num: int):
        self.log(f"Editing XML channel: file={xml_file}, channel_name={channel_name}, channel_num={channel_num}")
        result = subprocess.run(
            ["xmlstarlet", "ed", "--inplace", "-u", f"//_:OME/_:Image/_:Pixels/_:Channel[@ID='Channel:0:{channel_num}']/@Name", "-v",
             channel_name, "--insert",
             f"//_:OME/_:Image/_:Pixels/_:Channel[@ID='Channel:0:{channel_num}'][not(@Name)]", "-type", "attr", "--name", "Name",
             "-v", channel_name, xml_file],
            capture_output=True, text=True
        )
        self.log(f"Ran xmlstarlet for channel {channel_num}: {result.args}")
        print_result(result)

    def add_channels(self, channel_list: list):
        xml_file = os.path.join(self.output_dir, "ome.xml")
        self.log(f"Creating XML file for channels: {xml_file}")
        with open(xml_file, 'w') as f:
            result = subprocess.run(["tiffcomment", self.output_file], stdout=f)
            self.log(f"Ran tiffcomment to extract XML: {result.args}")
        for i, channel in enumerate(channel_list):
            self.log(f"Adding channel {i}: {channel}")
            self.edit_xml_channel(xml_file, channel, i)
        result = subprocess.run(["tiffcomment", "-set", xml_file, self.output_file], capture_output=True, text=True)
        self.log(f"Ran tiffcomment -set: {result.args}")
        print_result(result)
        os.remove(xml_file)
        self.log(f"Removed temporary XML file: {xml_file}")

    def convert_cli(self, channel_names: list):
        self.log("Starting OME-TIFF conversion pipeline.")
        processing_dir = "/output/processing"
        os.makedirs(processing_dir, exist_ok=True)
        self.log("Ensured processing directory exists: /output/processing")

        input_base = os.path.splitext(os.path.basename(self.input_file))[0]
        unique_id = str(uuid.uuid4())[:8]
        tile_dir = os.path.join(processing_dir, f"tiles_{input_base}_{unique_id}")
        if os.path.isdir(tile_dir):
            self.log(f"Removing existing tile directory: {tile_dir}")
            result = subprocess.run(["rm", "-rf", tile_dir], capture_output=True, text=True, check=True)

        bioformats2raw_cmd = ["bioformats2raw", self.input_file, tile_dir]
        if self.max_workers:
            bioformats2raw_cmd += ["--max-workers", str(self.max_workers)]
        self.log(f"Running bioformats2raw: {' '.join(bioformats2raw_cmd)}")
        result = subprocess.run(bioformats2raw_cmd, capture_output=True, text=True, check=True)
        print_result(result)

        self.log(f"Running raw2ometiff: input={tile_dir}, output={self.output_file}")
        result = subprocess.run(["raw2ometiff", tile_dir, self.output_file], capture_output=True, text=True, check=True)
        print_result(result)

        self.log(f"Removing tile directory: {tile_dir}")
        result = subprocess.run(["rm", "-rf", tile_dir], capture_output=True, text=True, check=True)
        print_result(result)

        if channel_names:
            self.log(f"Adding channels: {channel_names}")
            self.add_channels(channel_names)

    def convert_to_ome(self):
        channel_names = None
        if self.channel_file:
            self.log(f"Reading channel file: {self.channel_file}")
            df = pd.read_csv(self.channel_file, sep=",")
            if 'Marker' in df:
                channel_names = df['Marker'].tolist()
                self.log(f"Channel names from 'Marker': {channel_names}")
            elif 'Label' in df:
                channel_names = df['Label'].tolist()
                self.log(f"Channel names from 'Label': {channel_names}")
            else:
                channel_names = df.iloc[:, 1]
                self.log(f"Channel names from column 1: {channel_names}")
        self.convert_cli(channel_names)
        self.log("OME-TIFF conversion complete.")
        sys.exit(ResultCode.SUCCESS.value)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "-i",
        "--input_file",
        required=True,
        help="Full path and name of the input file."
    )
    parser.add_argument(
        '-o',
        '--output_file',
        required=True,
        help='Full path and name of the output file.'
    )
    parser.add_argument(
        '-c',
        '--channel_file',
        default=None,
        required=False,
        help='Full path and name of the channel file.'
    )
    parser.add_argument(
        '-d',
        '--debug',
        action='store_true',
        help='debug output.'
    )
    parser.add_argument(
        '--max_workers',
        default=None,
        help="Number of worker threads to use for bioformats2raw"
    )
    args = parser.parse_args()
    processor = TiffProcessor(args.input_file, args.output_file, args.channel_file, args.debug, args.max_workers)
    processor.convert_to_ome()