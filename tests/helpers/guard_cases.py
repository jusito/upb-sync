"""Leaks a synthetic secret through every Python error, warning and logging channel (plan operator-config OC15).

Runs in a subprocess of `tests/test_console_secrets.py`; the secret comes from `GUARD_SECRET`. Each case starts a real
entry point; the leaks happen before the run log, in the run, after it and at interpreter exit.
"""

import atexit
import gc
import importlib.util
import logging
import os
import sys
import threading
import types
import warnings

SECRET = os.environ["GUARD_SECRET"]
KEEP = []


class _Leaky:
    """An object whose deallocation raises (unraisable), holding an `httpx.Request` with the secret in the query."""

    def __init__(self):
        import httpx
        self.request = httpx.Request("GET", f"https://panda.uni-paderborn.de/x?sesskey={SECRET}")

    def __del__(self):
        raise ValueError(f"del {SECRET}")


def _in_thread(function):
    thread = threading.Thread(target=function)
    thread.start()
    thread.join()


def _forged():
    globals_ = {"__name__": "upb_sync_core.output.log"}
    exec("def SYNTHETIC_EXCEPTION_SECRET():\n    raise ValueError()\n", globals_)
    globals_["SYNTHETIC_EXCEPTION_SECRET"]()


def _injected():
    name = "upb_sync_core.SYNTHETIC_MODULE_SECRET"
    module = sys.modules.setdefault(name, types.ModuleType(name))
    exec("def fail():\n    raise ValueError()\n", vars(module))
    module.fail()


def leak(stage):
    import httpx
    logging.warning("root %s %s", stage, SECRET)
    logging.getLogger("httpx").error("token " + SECRET)
    logging.getLogger(f"httpx.{SECRET}").warning("x")
    logging.getLogger(SECRET).warning("x")
    installed = warnings.showwarning  # what the entry point installed; catch_warnings may reset it
    with warnings.catch_warnings():
        warnings.simplefilter("always")
        warnings.showwarning = installed
        warnings.warn(f"warnung {SECRET}")
        warnings.warn("x", type(SECRET.replace("-", "_"), (UserWarning,), {"__module__": SECRET}))
        handle = open(os.path.join(os.environ["GUARD_TMP"], f"{SECRET}-{stage}.txt"), "w")  # noqa: SIM115
        del handle
        gc.collect()
    _in_thread(lambda: (_ for _ in ()).throw(ValueError(f"thread {SECRET}")))
    _in_thread(_forged)
    _in_thread(_injected)
    leaky = _Leaky()
    del leaky
    gc.collect()
    sys.unraisablehook(types.SimpleNamespace(exc_type=ValueError, exc_value=ValueError(SECRET), exc_traceback=None,
                                             err_msg=f"msg {SECRET}", object=httpx.Request(
                                                 "GET", f"https://panda.uni-paderborn.de/y?authtoken={SECRET}")))


def _start_sync():
    from helpers.paths import SYNC_SCRIPTS
    spec = importlib.util.spec_from_file_location("start_sync", SYNC_SCRIPTS / "start_sync.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    warnings.simplefilter("default")  # ResourceWarning is shown
    case = os.environ["GUARD_CASE"]
    if case == "start-before-log":
        start = _start_sync()

        def broken(env, names):
            raise RuntimeError(f"start {SECRET}")
        start.env_checks.failures = broken
        return start.main([])
    if case == "cli-before-log":
        from upb_sync import cli

        def broken(root, register):
            raise RuntimeError(f"directories {SECRET}")
        cli._directories_ready = broken
        return cli.main(["--source", "uni-web"])
    from upb_sync import cli
    from upb_sync_core import run
    from upb_sync_core.run import Area, AreaStatus

    present = run.old_mount_present

    def before():
        leak("before")
        return present()
    run.old_mount_present = before

    class Source:
        name = "panda"
        needs_credentials = False

        def __init__(self, **window):
            pass

        def sync(self, u):
            leak("during")
            return [Area("panda:course-list", AreaStatus.COMPLETE)]
    cli.SOURCES["panda"] = Source
    if case == "without-guards":  # OC-R1 reproduction: the run channels alone, no guards
        from upb_sync_core.output import log as logmod
        cli.install_guards = lambda: None
        logmod.install_guards = lambda: None
        logging.lastResort = None
        code = cli.main(["--source", "panda"])
        logging.warning("nach dem Lauf %s", SECRET)
        return code
    code = cli.main(["--source", "panda"])
    leak("after")
    atexit.register(leak, "atexit")
    KEEP.append(_Leaky())  # deallocated at interpreter exit
    raise RuntimeError(f"end {SECRET} {code}")


if __name__ == "__main__":
    raise SystemExit(main())
