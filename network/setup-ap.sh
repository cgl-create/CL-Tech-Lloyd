#!/usr/bin/env bash
set -Eeuo pipefail
# Configure Lloyd as a standalone WPA2 access point. No upstream or NAT.
if [[ $EUID -ne 0 ]]; then echo "Run as root"; exit 1; fi
read -rp "Wi-Fi SSID [LloyD]: " AP_SSID; AP_SSID=${AP_SSID:-LloyD}
read -rsp "Wi-Fi WPA2 password: " AP_PASS; echo
read -rsp "Captive portal password: " PORTAL_PASS; echo
[[ ${#AP_PASS} -ge 8 && ${#AP_PASS} -le 63 ]] || { echo "Wi-Fi password must be 8-63 characters"; exit 1; }
[[ -n "$PORTAL_PASS" ]] || { echo "Portal password cannot be empty"; exit 1; }
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y hostapd dnsmasq iproute2
install -d -m 0700 /etc/lloyd
umask 077
cat >/etc/hostapd/hostapd.conf <<EOF
country_code=IN
interface=wlan0
driver=nl80211
ssid=$AP_SSID
hw_mode=g
channel=6
wmm_enabled=1
auth_algs=1
wpa=2
wpa_key_mgmt=WPA-PSK
rsn_pairwise=CCMP
wpa_passphrase=$AP_PASS
EOF
sed -i 's|^#\?DAEMON_CONF=.*|DAEMON_CONF="/etc/hostapd/hostapd.conf"|' /etc/default/hostapd
cat >/etc/dnsmasq.d/lloyd-ap.conf <<'EOF'
interface=wlan0
bind-dynamic
dhcp-range=192.168.50.20,192.168.50.150,255.255.255.0,12h
dhcp-option=option:router,192.168.50.1
dhcp-option=option:dns-server,192.168.50.1
domain-needed
bogus-priv
no-resolv
address=/#/192.168.50.1
EOF
cat >/etc/systemd/system/lloyd-ap-network.service <<'EOF'
[Unit]
Description=Lloyd standalone Wi-Fi AP interface
After=systemd-udev-settle.service
Before=hostapd.service dnsmasq.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/sbin/ip link set wlan0 up
ExecStart=/sbin/ip address replace 192.168.50.1/24 dev wlan0
ExecStop=/sbin/ip address flush dev wlan0
[Install]
WantedBy=multi-user.target
EOF
systemctl unmask hostapd
systemctl enable lloyd-ap-network.service hostapd dnsmasq
systemctl restart lloyd-ap-network.service
systemctl restart hostapd
systemctl restart dnsmasq
echo "Lloyd AP configured. Dashboard: http://192.168.50.1"
echo "Portal password is saved only in this local setup file? No: portal auth must be configured separately."
