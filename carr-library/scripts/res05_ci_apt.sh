#!/usr/bin/env bash
# CI fixture acquisition only; not used by the application or offline worker.
set -euo pipefail
source_dir="$1"
shift
(( $# > 0 )) || { echo 'No fixture packages requested' >&2; exit 2; }
# The saved-audio gate needs only the official Ubuntu repositories.
# Do not edit the runner's sources or let unrelated vendor feeds block it.
if [[ "${1-}" == --official-only ]]; then
    shift
    (( $# > 0 )) || { echo 'No fixture packages requested' >&2; exit 2; }
    ubuntu_sources="$source_dir/sources.list.d/ubuntu.sources"
    [[ -f "$ubuntu_sources" && -s "$ubuntu_sources" ]] || {
        echo 'The Ubuntu runner is missing its official APT source list.' >&2
        exit 2
    }
    apt_options=(-o "Dir::Etc::sourcelist=$ubuntu_sources" -o Dir::Etc::sourceparts=-
                 -o Acquire::http::Timeout=12 -o Acquire::https::Timeout=12 -o Acquire::Retries=2)
    sudo apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update -q
    sudo apt-get "${apt_options[@]}" install -y --no-install-recommends "$@"
    exit 0
fi
# The EC2 regional mirror stalled both Linux jobs in run 48092001895.
# Retain the Ubuntu suites, components, Signed-By fields and archive signing.
# Change only the observed mirror URI, not arbitrary package sources.
for source_file in "$source_dir/sources.list" "$source_dir"/sources.list.d/*.sources "$source_dir"/sources.list.d/*.list; do
    [[ -f "$source_file" ]] || continue
    if grep -Eq 'https?://us-east-1\.ec2\.archive\.ubuntu\.com/ubuntu([/[:space:]]|$)' "$source_file"; then
        sudo sed -i -E 's#https?://us-east-1\.ec2\.archive\.ubuntu\.com/ubuntu([/[:space:]]|$)#https://archive.ubuntu.com/ubuntu\1#g' "$source_file"
    fi
done
apt_options=(-o Acquire::http::Timeout=12 -o Acquire::https::Timeout=12 -o Acquire::Retries=2)
sudo apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update -q
sudo apt-get "${apt_options[@]}" install -y --no-install-recommends "$@"
