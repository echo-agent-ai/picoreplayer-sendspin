.PHONY: test build clean

test:
	./scripts/test.sh

build:
	./scripts/build.sh

clean:
	rm -rf build/work build/out
