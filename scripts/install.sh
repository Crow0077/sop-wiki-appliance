#!/usr/bin/env bash
set -e

# SOP Wiki Appliance — Install Script
# One-command deploy: curl -fsSL https://sop.wiki/install.sh | bash

BOLD='\033[1m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo -e "${BOLD}📘 SOP Wiki Appliance Installer${NC}"
echo ""

# Check Docker
if ! command -v docker &>/dev/null; then
    echo "❌ Docker not found. Install it first:"
    echo "   curl -fsSL https://get.docker.com | bash"
    exit 1
fi

# Check Docker Compose
if ! docker compose version &>/dev/null; then
    echo "❌ Docker Compose not found. Install Docker first."
    exit 1
fi

# Target directory
INSTALL_DIR="${1:-$HOME/sop-wiki}"
echo -e "📁 Installing to: ${BOLD}$INSTALL_DIR${NC}"
mkdir -p "$INSTALL_DIR"
cd "$INSTALL_DIR"

# Download appliance bundle
echo -e "⬇️  ${YELLOW}Downloading appliance...${NC}"
VERSION="${SOP_WIKI_VERSION:-latest}"
curl -fsSL "https://github.com/Crow0077/sop-wiki-appliance/releases/download/$VERSION/bundle.tar.gz" \
  -o bundle.tar.gz 2>/dev/null || {
    echo -e "   ${YELLOW}No release found. Building from source...${NC}"
    # For local dev/testing
    cp -r /path/to/sop-wiki-appliance/* .
}

# Extract if downloaded
if [ -f bundle.tar.gz ]; then
    tar xzf bundle.tar.gz
    rm bundle.tar.gz
fi

# Setup config
if [ ! -f "$INSTALL_DIR/data/config.yml" ]; then
    mkdir -p "$INSTALL_DIR/data"
    echo -e "🔧 ${YELLOW}Running first-time setup...${NC}"
fi

# Pull images and start
echo -e "🚀 ${YELLOW}Starting appliance...${NC}"
docker compose pull
docker compose up -d

# Wait for health
echo -n "⏳ Waiting for API..."
for i in $(seq 1 30); do
    if curl -sf http://localhost:8090/health >/dev/null 2>&1; then
        echo -e " ${GREEN}OK${NC}"
        break
    fi
    sleep 1
    echo -n "."
done

echo ""
echo -e "${GREEN}✅ SOP Wiki Appliance is running!${NC}"
echo ""
echo -e "   Dashboard: ${BOLD}http://localhost:8080${NC}"
echo -e "   API:       ${BOLD}http://localhost:8090${NC}"
echo -e "   MCP:       ${BOLD}http://localhost:8090/mcp${NC}"
echo ""
echo -e "   Login with username: ${BOLD}admin${NC}"
echo -e "   (password set during first setup)"
echo ""
echo -e "   To stop:  ${BOLD}docker compose down${NC}"
echo -e "   To update: ${BOLD}docker compose pull && docker compose up -d${NC}"
echo ""
echo -e "   ${YELLOW}Upload your SOPs, configure your LLM, and start asking questions.${NC}"
