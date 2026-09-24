# Builds the two players used by the testbed:
#   godash-vod/  -> VoD client               (testbed host h2)
#   godash-lll/  -> low-latency live client  (testbed host h3)
#
# The players depend on quic-go v0.25, which only compiles with Go 1.16-1.18.
# Any Go >= 1.21 can build them anyway: GOTOOLCHAIN makes `go` download and
# run go1.17.8 for this build only (nothing else on your system is touched).

GO      ?= go
GO_PIN  := go1.17.8
GO_MINOR := $(shell $(GO) version 2>/dev/null | sed -E 's/.*go1\.([0-9]+).*/\1/')

ifeq ($(GO_MINOR),)
  $(error Go not found. Run ./install.sh, or install Go 1.21+ and put it on your PATH)
endif
ifeq ($(shell test $(GO_MINOR) -ge 21 && echo yes),yes)
  GOENV := GOTOOLCHAIN=$(GO_PIN)
else ifeq ($(shell test $(GO_MINOR) -le 18 && echo yes),yes)
  GOENV :=
else
  $(error Go 1.19/1.20 cannot build quic-go v0.25. Install Go 1.21+ (or 1.17) and retry)
endif

PLAYERS := godash-vod godash-lll

.PHONY: all clean $(PLAYERS)

all: $(PLAYERS)

$(PLAYERS):
	cd $@ && $(GOENV) $(GO) build -o godash .
	@echo "built $@/godash"

clean:
	rm -f godash-vod/godash godash-lll/godash
