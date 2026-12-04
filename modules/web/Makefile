# web targets. Run from the repo root as `make -C modules/web <target>`.
.PHONY: install run mock test lint fmt build docker
install:
	pnpm install
run:
	pnpm dev
mock:
	pnpm mock
test:
	pnpm test
lint:
	pnpm lint
fmt:
	pnpm fmt
build:
	pnpm build
docker:
	docker build -f Dockerfile -t barn/web:dev ../..
