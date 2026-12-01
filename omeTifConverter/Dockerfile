FROM python:3

RUN apt-get update -y -q \
    && apt-get install -y -q xmlstarlet

ENV CONDA_DIR /opt/conda
RUN wget --quiet https://repo.anaconda.com/miniconda/Miniconda3-latest-Linux-x86_64.sh -O ~/miniconda.sh && \
    /bin/bash ~/miniconda.sh -b -p /opt/conda

ENV PATH=$CONDA_DIR/bin:$PATH

RUN conda tos accept --override-channels --channel https://repo.anaconda.com/pkgs/main \
 && conda tos accept --override-channels --channel https://repo.anaconda.com/pkgs/r \
 && conda install --yes ome::bioformats2raw \
 && conda install --yes ome::raw2ometiff \
 && conda install --yes bioconda::bftools

RUN mkdir /processing
WORKDIR /usr/src/app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY ome_converter.py .
ENV PYTHONUNBUFFERED=1

ENTRYPOINT ["python","-u", "./ome_converter.py"]
