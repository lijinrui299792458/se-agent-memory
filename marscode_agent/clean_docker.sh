#!/bin/bash

exit # failproof

echo "===== Removing ckpt containers"

containers=$(docker ps -a --format '{{.ID}} {{.Image}}' | awk '$2 ~ /^(ckpt-|hub\.byted\.org\/swe-bench-|swebench\/sweb\.eval\.|mswebench\/|hub\.byted\.org\/swebenchpro\/sweap-images)/ {print $1}')

if [ -n "$containers" ]; then
    docker stop $containers -t 0
    docker rm $containers
fi

#echo "===== Removing ckpt images"
#
#images=$(docker images --format '{{.Repository}}:{{.Tag}} {{.ID}}' | awk '$1 ~ /^ckpt-/ {print $2}')
#
#if [ -n "$images" ]; then
#    docker rmi $images
#fi

echo "===== Done"
