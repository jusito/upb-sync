# UPB Sync: Syncthing für den Gerätesync (spec §5.7, D391); nur Skripte und .stignore-Vorlage auf dem offiziellen Image.
FROM syncthing/syncthing:2.1.7@sha256:2b71da7c0d0a91a6ae5285ad079226fecc0a365d08b27720e1f7037b018f7546 AS runtime
# style-except: runtime_command Start, Einrichtung und Abgleich des Dienstes (plan device-sync §4–§6)
COPY --chmod=755 services/syncthing/scripts/initialize_syncthing.sh \
    services/syncthing/scripts/start_syncthing.sh \
    services/syncthing/scripts/configure_syncthing.sh \
    /usr/local/bin/
# Ohne --chmod: BuildKit gäbe sonst auch dem neu angelegten Ordner 0644 (Probe P5, D420); Modus 0644 aus Git.
COPY services/syncthing/config/stignore /usr/local/share/upb-sync/stignore
# Ersetzt ["/bin/entrypoint.sh", "/bin/syncthing"] des Basisimages (B12, DSS-R1).
ENTRYPOINT ["start_syncthing.sh"]
CMD []
