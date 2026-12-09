.PHONY: data store test demo eval
data:
	python scripts/download_data.py
store: data
	python -m transpose.build
test:
	python -m pytest -q
eval:
	python -m transpose.evalrun
demo:
	python -m transpose.web.app
