# Docker image size reduction

Multi-stage builds cut our API image from 1.4 GB to 210 MB. Copy the dependency manifest before the source code so that the layer cache survives code changes. Run the process as a non-root user. A .dockerignore file keeps node_modules and .git out of the build context. Alpine images are small, but musl breaks some Python wheels, so we use the slim Debian base.
