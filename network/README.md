# Lloyd standalone AP and captive portal

## Standalone Wi-Fi
Run `sudo bash /opt/lloyd/network/setup-ap.sh` after installing Lloyd. This configures wlan0 as WPA2 AP, DHCP/DNS on 192.168.50.0/24, gateway 192.168.50.1. It deliberately does not enable IP forwarding, NAT, or internet sharing.

Before starting hostapd, ensure NetworkManager/systemd-networkd is not managing wlan0. Keep an Ethernet or local-console administration path available.

## Captive portal
After updating the Lloyd source and restarting `lloyd-web.service`, configure the portal password locally:

```bash
sudo bash /opt/lloyd/network/setup-portal.sh
```

The script prompts twice without echoing the password, stores only a PBKDF2-HMAC-SHA256 password hash and a random signing key in root-owned `/etc/lloyd`, and restarts the web service.

- Portal URL: `http://192.168.50.1/portal`
- Username: `LloyD`
- Session: signed, HttpOnly, SameSite=Lax cookie with a 12-hour expiry.
- Dashboard pages and API endpoints require a valid session. Unauthenticated API calls receive HTTP 401; browser requests redirect to the portal.
- Login is served locally; no external scripts or services are used.
- No internet routing, forwarding, or NAT is enabled.

Some phones do not automatically display a captive-network popup. If it does not appear, open `http://192.168.50.1/portal` manually. HTTPS interception is not performed.
