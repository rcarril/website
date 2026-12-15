.PHONY: build test publish verify

build:
	python3 -B build.py

test:
	python3 -B -m unittest discover -s tests

publish:
	python3 -B publish.py

verify:
	python3 -B publish.py verify
