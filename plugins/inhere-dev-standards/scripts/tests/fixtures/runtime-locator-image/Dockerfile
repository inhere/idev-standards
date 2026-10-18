ARG PYTHON_IMAGE=python:3.14
FROM ${PYTHON_IMAGE}

COPY skills/inhere-load-standards/scripts/runtime_locator.py \
  /opt/idev-std-bootstrap/runtime_locator.py

# Callers that ship the fixed PATH entry add, from a build context that
# contains the cmd/idevstd linux build:
#   COPY tmp/idev-std/dist/linux-amd64/idevstd /opt/idev-std-bootstrap/idevstd
#   ENV PATH=/opt/idev-std-bootstrap:$PATH
# The Adapter below stays the recovery entry when the binary is absent.

ENTRYPOINT ["python3", "/opt/idev-std-bootstrap/runtime_locator.py"]
