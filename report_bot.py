#!/usr/bin/env python3
"""Bot Discord: kirim pesan di channel lalu buat thread "Report Tim dd/mm/yyyy".

Hanya pakai library standar Python (tanpa pip install). Pakai Discord REST API,
jadi tidak perlu bot online terus; cukup dijalankan sekali per hari (GitHub Actions).

Environment variable:
  DISCORD_BOT_TOKEN   (wajib) token bot
  DISCORD_CHANNEL_ID  (wajib) ID channel teks tempat pesan dikirim
  DRY_RUN=1           (opsional) hanya cetak apa yang akan dikirim, tidak kirim apa pun
  FORCE=1             (opsional) abaikan cek akhir pekan/libur (untuk tes manual)
  MESSAGE_TEXT        (opsional) isi pesan; {tanggal} diganti dd/mm/yyyy
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone

WIB = timezone(timedelta(hours=7))
API = os.environ.get("DISCORD_API_BASE", "https://discord.com/api/v10")

# Libur tim (inklusif). Tambah baris baru di sini kalau ada libur lain.
LIBUR = [
    (date(2026, 12, 25), date(2027, 1, 3)),
]

DEFAULT_MESSAGE = (
    "📋 **Report Tim {tanggal}**\n"
    "Selamat pagi tim! Isi report harian kalian di thread di bawah ya."
)


def log(msg):
    print(msg, flush=True)


def discord(method, path, token, body=None):
    """Panggil Discord REST API. Retry sekali-dua kali kalau kena rate limit."""
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(3):
        req = urllib.request.Request(
            API + path,
            data=data,
            method=method,
            headers={
                "Authorization": "Bot " + token,
                "Content-Type": "application/json",
                "User-Agent": "DiscordBot (daily-report, 1.0)",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            raw = e.read().decode(errors="replace")
            if e.code == 429 and attempt < 2:
                try:
                    wait = float(json.loads(raw).get("retry_after", 2))
                except Exception:
                    wait = 2
                log(f"Kena rate limit, tunggu {wait}s lalu coba lagi...")
                time.sleep(wait + 0.5)
                continue
            raise RuntimeError(f"Discord {method} {path} -> HTTP {e.code}: {raw}") from None


def hari_libur(d):
    for start, end in LIBUR:
        if start <= d <= end:
            return True
    return False


def thread_sudah_ada(token, channel_id, nama):
    """True kalau thread dengan nama itu sudah ada (cegah duplikat kalau job jalan dua kali)."""
    try:
        ch = discord("GET", f"/channels/{channel_id}", token)
        guild_id = ch.get("guild_id")
        if not guild_id:
            return False
        aktif = discord("GET", f"/guilds/{guild_id}/threads/active", token)
        for t in aktif.get("threads", []):
            if t.get("parent_id") == str(channel_id) and t.get("name") == nama:
                return True
    except Exception as e:  # cek ini hanya pengaman; kalau gagal, lanjut kirim
        log(f"Peringatan: cek duplikat gagal ({e}). Lanjut kirim.")
    return False


def main():
    token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    channel_id = os.environ.get("DISCORD_CHANNEL_ID", "").strip()
    dry = os.environ.get("DRY_RUN") == "1"
    force = os.environ.get("FORCE") == "1"

    if not dry and (not token or not channel_id):
        log("Error: DISCORD_BOT_TOKEN dan DISCORD_CHANNEL_ID harus diisi (GitHub Secrets).")
        return 1

    sekarang = datetime.now(WIB)
    hari_ini = sekarang.date()
    tanggal = sekarang.strftime("%d/%m/%Y")
    nama_thread = f"Report Tim {tanggal}"

    if not force:
        if hari_ini.weekday() >= 5:
            log(f"{tanggal} akhir pekan, dilewati.")
            return 0
        if hari_libur(hari_ini):
            log(f"{tanggal} masa libur tim, dilewati.")
            return 0

    isi = os.environ.get("MESSAGE_TEXT", "").strip() or DEFAULT_MESSAGE
    isi = isi.replace("{tanggal}", tanggal)

    if dry:
        log("[DRY RUN] Tidak ada yang dikirim.")
        log(f"Thread : {nama_thread}")
        log(f"Pesan  :\n{isi}")
        return 0

    if thread_sudah_ada(token, channel_id, nama_thread):
        log(f'Thread "{nama_thread}" sudah ada, tidak kirim lagi.')
        return 0

    msg = discord("POST", f"/channels/{channel_id}/messages", token, {"content": isi})
    log(f"Pesan terkirim (id {msg['id']}).")

    thread = discord(
        "POST",
        f"/channels/{channel_id}/messages/{msg['id']}/threads",
        token,
        {"name": nama_thread, "auto_archive_duration": 4320},  # arsip otomatis 3 hari
    )
    log(f'Thread "{thread.get("name")}" dibuat (id {thread["id"]}).')
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log(f"Gagal: {e}")
        sys.exit(1)
