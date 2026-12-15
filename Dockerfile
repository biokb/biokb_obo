FROM python:3.14-alpine
WORKDIR /code
COPY src ./src/
COPY pyproject.toml README.md ./
RUN pip install .
CMD ["fastapi", "run","src/biokb_obo/api/main.py"]
