# Lloyd standalone AP

Run `sudo bash /opt/lloyd/network/setup-ap.sh` after installing Lloyd. This configures wlan0 as a WPA2 access point, DHCP/DNS on 192.168.50.0/24, and gateway 192.168.50.1. It deliberately does not enable IP forwarding, NAT, internet sharing, or a captive portal.

Keep Ethernet or local-console administration available while changing Wi-Fi management. If NetworkManager manages wlan0, release it before starting hostapd:

```bash
sudo nmcli device set wlan0 managed no
sudo systemctl restart hostapd dnsmasq
iw dev wlan0 info
```

The Lloyd dashboard is open without a portal login:
- Home LAN: `http://cgl-labz.local`
- Lloyd AP: `http://192.168.50.1`

The hostname is advertised by Avahi/mDNS on networks that support it. On the standalone AP, dnsmasq's local wildcard DNS resolves hostnames to the Pi gateway.
