# Sandbox image for the Only-You Elf.
# OpenShell's default base image has no curl; OpenClaw's mirror mode needs python3.
FROM nvcr.io/nvidia/base/ubuntu:24.04
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl ca-certificates python3 \
 && rm -rf /var/lib/apt/lists/*
