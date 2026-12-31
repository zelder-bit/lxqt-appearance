#!/usr/bin/env sh
set -eu

REPO_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
BIN_DIR="${HOME}/.local/bin"
APP_DIR="${HOME}/.local/share/applications"

if [ "${1:-}" = "--uninstall" ]; then
    rm -f "${BIN_DIR}/lxqt-appearance" "${APP_DIR}/lxqt-appearance.desktop"
    echo "Uninstalled lxqt-appearance."
    exit 0
fi

chmod +x "${REPO_DIR}/lxqt-appearance"
mkdir -p "${BIN_DIR}" "${APP_DIR}"
ln -sf "${REPO_DIR}/lxqt-appearance" "${BIN_DIR}/lxqt-appearance"
sed "s|^Exec=.*|Exec=${BIN_DIR}/lxqt-appearance|" "${REPO_DIR}/lxqt-appearance.desktop" > "${APP_DIR}/lxqt-appearance.desktop"
chmod 644 "${APP_DIR}/lxqt-appearance.desktop"

echo "Installed:"
echo "  ${BIN_DIR}/lxqt-appearance -> ${REPO_DIR}/lxqt-appearance"
echo "  ${APP_DIR}/lxqt-appearance.desktop"
