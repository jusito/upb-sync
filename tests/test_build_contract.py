"""OD8: image contract of the build ID (D65, plan ops-diagnostics §4.2): only the commit file reaches the image.

Plan repo-layout §6 (RL5): one image per service, each Dockerfile with its own `Dockerfile.dockerignore` next to it;
the build ID only in the images of the sync and the encoding service.
"""

import re

from helpers.paths import ROOT

SERVICES = {"sync": "upb-sync", "encode-videos": "upb-sync-encode-videos", "util": "upb-sync-util",
            "calendar-sync": "upb-sync-calendar-sync"}
WITH_BUILD_INFO = ("sync", "encode-videos", "calendar-sync")


def _dockerfile(service):
    return (ROOT / "services" / service / "Dockerfile").read_text(encoding="utf-8")


def _ignore(path):
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")]


def _instructions(dockerfile):
    """Dockerfile instructions with joined continuation lines, without comments."""
    joined = re.sub(r"\\\n", " ", dockerfile)
    return [line.strip() for line in joined.splitlines() if line.strip() and not line.lstrip().startswith("#")]


def _stages(dockerfile):
    stages, current = {}, None
    for line in _instructions(dockerfile):
        m = re.fullmatch(r"FROM\s+\S+\s+AS\s+(\S+)", line)
        if m:
            current = m.group(1)
            stages[current] = []
        elif current is not None:
            stages[current].append(line)
    return stages


def test_dockerignore_admits_from_git_only_head_refs_and_packed_refs():
    for service in SERVICES:
        ignore = _ignore(ROOT / "services" / service / "Dockerfile.dockerignore")
        assert ignore[0] == "*", service
        git = ["!.git/HEAD", "!.git/refs/", "!.git/packed-refs"] if service in WITH_BUILD_INFO else []
        assert [p for p in ignore if ".git" in p] == git, service
        assert ("!scripts/build/read_build_commit.py" in ignore) == (service in WITH_BUILD_INFO), service
        # The .env exclusions stay last, so no later exception re-admits an operator file.
        assert ignore[-2:] == ["**/*.env*", "**/.env*"], service


def test_dockerignore_admits_only_the_workspace_root_the_core_and_its_own_service():
    for service in SERVICES:
        admitted = [p for p in _ignore(ROOT / "services" / service / "Dockerfile.dockerignore") if p.startswith("!")]
        build_info = ["!scripts/build/read_build_commit.py", "!.git/HEAD", "!.git/refs/", "!.git/packed-refs"]
        assert admitted == ["!pyproject.toml", "!uv.lock", "!packages/core/", f"!services/{service}/",
                            *(build_info if service in WITH_BUILD_INFO else [])], service


def test_root_dockerignore_admits_nothing():
    assert _ignore(ROOT / ".dockerignore") == ["*"]


def test_each_image_installs_only_its_member():
    for service, member in SERVICES.items():
        stages = _stages(_dockerfile(service))
        for stage in ("dependencies", "builder"):
            (sync,) = [line for line in stages[stage] if "uv sync" in line]
            assert f"--package {member};" in sync, (service, stage)
        copies = " ".join(line for line in stages["builder"] if line.startswith("COPY"))
        assert set(re.findall(r"services/[^/ ]+/", copies)) == {f"services/{service}/"}, service


def test_only_the_encoding_service_installs_ffmpeg():
    assert (ROOT / "services/encode-videos/scripts/install_ffmpeg.sh").is_file()
    assert not (ROOT / "scripts/build/install_ffmpeg.sh").exists()
    for service in SERVICES:
        assert ("install_ffmpeg.sh" in _dockerfile(service)) == (service == "encode-videos"), service


def test_util_image_has_no_build_info():
    dockerfile = _dockerfile("util")
    assert "build-info" not in _stages(dockerfile) and "read_build_commit" not in dockerfile


def test_build_info_stage_reads_the_commit_from_a_bind_mounted_context():
    for service in WITH_BUILD_INFO:
        dockerfile = _dockerfile(service)
        (run,) = [line for line in _stages(dockerfile)["build-info"] if line.startswith("RUN")]
        assert "--mount=type=bind,source=.,target=/context" in run
        assert ("--mount=type=bind,source=scripts/build/read_build_commit.py,"
                "target=/usr/local/bin/read_build_commit.py") in run
        assert run.endswith("read_build_commit.py /context /build-info/commit;")
        assert re.search(r"^FROM \$\{PYTHON_IMAGE\} AS build-info$", dockerfile, re.M)


def test_runtime_copies_only_the_commit_file_from_build_info_last_before_user():
    for service in WITH_BUILD_INFO:
        runtime = _stages(_dockerfile(service))["runtime"]
        copies = [line for line in runtime if "build-info" in line]
        assert copies == ["COPY --from=build-info /build-info/commit /usr/local/share/upb-sync/build-commit"]
        assert runtime[runtime.index(copies[0]) + 1] == "USER upb-sync"
        files = [line for line in runtime if line.split()[0] in ("COPY", "ADD")]
        assert files[-1] == copies[0]


def test_no_stage_copies_git_and_only_build_info_mounts_the_whole_context():
    for service in SERVICES:
        for name, lines in _stages(_dockerfile(service)).items():
            for line in lines:
                if line.split()[0] in ("COPY", "ADD"):
                    assert ".git" not in line and not re.search(r"\s\.\s", line), (service, name, line)
                if "source=.," in line:
                    assert name == "build-info", (service, name)


# DS5 (plan device-sync §3.1; D391, DSS-R1): the Syncthing image adds only scripts and the .stignore template.

def test_syncthing_image_is_the_pinned_official_image_with_scripts_ds5():
    dockerfile = _dockerfile("syncthing")
    instructions = _instructions(dockerfile)
    assert re.fullmatch(r"FROM syncthing/syncthing:2\.1\.7@sha256:[0-9a-f]{64} AS runtime", instructions[0])
    assert instructions[0] == ("FROM syncthing/syncthing:2.1.7@sha256:"
                               "2b71da7c0d0a91a6ae5285ad079226fecc0a365d08b27720e1f7037b018f7546 AS runtime")
    assert [line.split()[0] for line in instructions] == ["FROM", "COPY", "COPY", "HEALTHCHECK", "ENTRYPOINT", "CMD"]
    assert instructions[-2:] == ['ENTRYPOINT ["start_syncthing.sh"]', "CMD []"]
    copies = [line.split() for line in instructions if line.startswith("COPY")]
    assert copies[0] == ["COPY", "--chmod=755", *(f"services/syncthing/scripts/{name}" for name in (
        "initialize_syncthing.sh", "start_syncthing.sh", "configure_syncthing.sh")), "/usr/local/bin/"]
    assert copies[1] == ["COPY", "services/syncthing/config/stignore", "/usr/local/share/upb-sync/stignore"]
    assert "# style-except: runtime_command" in dockerfile


def test_syncthing_dockerignore_admits_only_scripts_and_template_ds5():
    assert _ignore(ROOT / "services/syncthing/Dockerfile.dockerignore") == [
        "*", "!services/syncthing/scripts/", "!services/syncthing/config/", "**/*.env*", "**/.env*"]


# VPN5 (plan vpn §3.2; D433, D510): the VPN image, Alpine with pinned digest and package versions, four scripts, one file.

def test_vpn_image_is_pinned_alpine_with_scripts_and_configuration_vpn5():
    dockerfile = _dockerfile("vpn")
    instructions = _instructions(dockerfile)
    assert re.fullmatch(r"FROM alpine:3\.22@sha256:[0-9a-f]{64} AS runtime", instructions[0])
    assert [line.split()[0] for line in instructions] == ["FROM", "RUN", "COPY", "COPY", "HEALTHCHECK", "ENTRYPOINT",
                                                         "CMD"]
    (run,) = [line for line in instructions if line.startswith("RUN")]
    packages = re.findall(r"(\S+)=(\S+?);?(?=\s|$)", run.split("apk add --no-cache", 1)[1])
    assert run.startswith("RUN set -eux;") and [name for name, _ in packages] == ["openvpn", "iproute2", "openssl"]
    assert all(re.fullmatch(r"\d+(\.\d+)+-r\d+", version) for _, version in packages)
    copies = [line.split() for line in instructions if line.startswith("COPY")]
    assert copies[0] == ["COPY", "--chmod=0755", "services/vpn/scripts/start_vpn.sh",
                         "services/vpn/scripts/report_vpn_state.sh", "services/vpn/scripts/log_vpn_event.sh",
                         "services/vpn/scripts/prepare_vpn_logs.sh", "/usr/local/bin/"]  # D510
    assert copies[1] == ["COPY", "services/vpn/config/upb-vpn.ovpn", "/etc/openvpn/upb-vpn.ovpn"]
    assert "# style-except: runtime_command" in dockerfile
    assert instructions[-3] == ('HEALTHCHECK --interval=60s --timeout=5s --start-period=120s --retries=3 '
                                'CMD ["test", "-e", "/run/vpn/connected"]')
    assert instructions[-2:] == ['ENTRYPOINT ["start_vpn.sh"]', "CMD []"]
    assert "USER" not in [line.split()[0] for line in instructions]  # root with NET_ADMIN only (D433)


def test_vpn_dockerignore_admits_only_scripts_and_configuration_vpn5():
    assert _ignore(ROOT / "services/vpn/Dockerfile.dockerignore") == [
        "*", "!services/vpn/scripts/", "!services/vpn/config/", "**/*.env*", "**/.env*"]
