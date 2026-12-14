FROM python:3.13-slim

# git for gh-deploy and the myPyllant install, cairo for social cards
RUN apt-get update \
  && apt-get install -y --no-install-recommends git libcairo2 \
  && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir \
  properdocs \
  mkdocs-materialx[imaging] \
  mkdocstrings[python] \
  mkdocs-glightbox \
  mkdocs-redirects \
  mkdocs-nav-weight \
  git+https://github.com/signalkraft/myPyllant.git

WORKDIR /docs

COPY .git .
COPY docs/ .

ENTRYPOINT ["properdocs"]
