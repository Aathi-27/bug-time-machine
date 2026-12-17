# Replay a capsule in a container, on any machine with Finch or Docker.
#   finch build -t btm-replay:local .
#   finch run --rm -v "$PWD/capsules:/app/capsules" btm-replay:local replay <capsule-id>
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    BTM_CAPSULE_DIR=/app/capsules

COPY btm ./btm
COPY demo ./demo

ENTRYPOINT ["python", "-m", "btm"]
CMD ["list"]
