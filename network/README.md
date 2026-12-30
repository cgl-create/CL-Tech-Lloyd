# Lloyd standalone AP (Pi 3B+)

Run `sudo bash /opt/lloyd/network/setup-ap.sh` after installing Lloyd.

This configures wlan0 as WPA2 AP, DHCP/DNS on 192.168.50.0/24, gateway 192.168.50.1. It deliberately does not enable IP forwarding, NAT, or internet sharing. DNS names resolve to the local gateway for captive-portal discovery.

Credentials are entered locally and the WPA2 key is stored in /etc/hostapd/hostapd.conf (root-managed). The current web server does not yet enforce captive-portal authentication; do not treat the DNS redirect alone as access control. Test hostapd/AP mode and ensure NetworkManager or systemd-networkd is not managing wlan0 before deployment.
