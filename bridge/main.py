"""Start the bridge. Run by the jalasetu.service unit."""
import base64
import logging
import signal
import sys
import threading

from mail import Mailer
from router import Router
from settings import DATA, Settings, load_channels

EXIT_NOT_CONFIGURED = 78  # the service unit does not restart on this

log = logging.getLogger("jalasetu")


def start_web(settings, router, radios, lxmf):
    """The web page is an extra: whatever goes wrong here must not stop the bridge."""
    if not settings.web_port:
        return
    if not settings.web_password:
        log.info("web page is off: set WEB_PASSWORD in jalasetu.env to switch it on")
        return
    try:
        from status import Status
        from web import WebServer
        WebServer(Status(settings, router, radios, lxmf).snapshot, settings.web_bind,
                  settings.web_port, settings.web_password, router.send_web, router.send_dm).start()
    except Exception as error:
        log.error("web page not started: %s", error)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        settings = Settings()
        channels = load_channels()
    except (ValueError, OSError) as error:
        # a typo in the settings: restarting every 10 seconds would not fix it
        log.error("cannot read the settings: %s", error)
        return EXIT_NOT_CONFIGURED

    wanted = {name: device for name, device in
              (("meshtastic", settings.meshtastic), ("meshcore", settings.meshcore)) if device}
    if not wanted:
        log.error("no radio configured: set MESHTASTIC and/or MESHCORE in jalasetu.env")
        return EXIT_NOT_CONFIGURED
    # Never guess a channel: without one the bridge could end up on a public one.
    missing = [name for name in wanted if not channels.get(name, {}).get("index")]
    if missing:
        log.error("no bridge channel for %s: run 'sudo ./install/install.sh channels'", ", ".join(missing))
        return EXIT_NOT_CONFIGURED

    router = Router(Mailer(settings.smtp_server, settings.smtp_port, settings.smtp_user,
                           settings.smtp_password, settings.mail_from, settings.mail_allowed,
                           settings.mail_per_hour))
    radios = []
    if "meshtastic" in wanted:
        from meshtastic_link import MeshtasticLink
        key = channels["meshtastic"].get("key")
        radios.append(MeshtasticLink(wanted["meshtastic"], channels["meshtastic"]["index"],
                                     channels["meshtastic"]["name"], router.receive, router.guard,
                                     key=base64.b64decode(key) if key else None))
    if "meshcore" in wanted:
        from meshcore_link import MeshCoreLink
        radios.append(MeshCoreLink(wanted["meshcore"], channels["meshcore"]["index"],
                                   channels["meshcore"]["name"], router.receive, router.guard))

    from lxmf_link import LxmfLink
    lxmf = LxmfLink(settings, DATA, router.receive)

    router.sides = {radio.name: radio for radio in radios}
    router.sides["lxmf"] = lxmf
    router.start()
    for radio in radios:
        radio.start()
    lxmf.start()
    log.info("bridge '%s' running, LXMF address %s", settings.name, lxmf.address)
    start_web(settings, router, radios, lxmf)

    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    stop.wait()
    for radio in radios:
        radio.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
