#!/bin/bash
# fetch.sh <folder>: the open data of the scene, 1500 x 1300 m around the Gare de Lyon, Paris (terms: README.md)
set -e; mkdir -p "$1"; cd "$1"; BB=652900,6860200,654400,6861500; I="https://data.geopf.fr"
for k in MNT MNS; do curl -sf -o "$(echo $k | tr A-Z a-z).bil" "$I/wms-r/wms?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&LAYERS=IGNF_LIDAR-HD_${k}_ELEVATION.ELEVATIONGRIDCOVERAGE.LAMB93&STYLES=&CRS=EPSG:2154&BBOX=$BB&WIDTH=3000&HEIGHT=2600&FORMAT=image/x-bil;bits=32"; done
Q="$I/wfs/ows?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&OUTPUTFORMAT=application/json"
curl -sf -o bat.json "$Q&TYPENAMES=BDTOPO_V3:batiment&SRSNAME=EPSG:2154&COUNT=5000&BBOX=$BB,EPSG:2154"
curl -sfG -o aus_zich.json "$Q&TYPENAMES=VIGINOND-DIFFUSION:zich&COUNT=1000" --data-urlencode "CQL_FILTER=lbstationhydro LIKE '%Austerlitz%'"
curl -sf -o trees.json "https://opendata.paris.fr/api/explore/v2.1/catalog/datasets/les-arbres/exports/json?where=in_bbox(geo_point_2d,48.8395,2.3585,48.8520,2.380)&select=geo_point_2d,hauteurenm,circonferenceencm"
curl -sfL -A Mozilla/5.0 -o m.csv "https://www.reperesdecrues.developpement-durable.gouv.fr/recherche/recherche_repere/export/csv?departement%5B75%5D=75&date_crue_debut=1910-01-01&date_crue_fin=1910-12-31"
ls -la
