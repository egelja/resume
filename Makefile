# Build the CV and short CV from data/cv.yaml. Output goes to build/.
export PATH := /Library/TeX/texbin:$(PATH)
BUILD := uv run build.py

.PHONY: all cv resume fonts list watch clean

all:
	$(BUILD) all

cv resume:
	$(BUILD) $@

fonts:
	$(BUILD) fonts

list:
	$(BUILD) --list all

watch:
	$(BUILD) --watch all

clean:
	rm -rf build
