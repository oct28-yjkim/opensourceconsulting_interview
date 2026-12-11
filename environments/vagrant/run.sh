#!/usr/bin/env bash
# WSL의 Linux Vagrant로 Windows VirtualBox를 제어한다. .vagrant의 기존 VM ID를 재사용한다.
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
action="${1:-status}"
shift || true
export PATH="$ROOT/.tools/bin:/mnt/c/Program Files/Oracle/VirtualBox:$PATH"
if grep -qi microsoft /proc/sys/kernel/osrelease; then
  export PATH="$ROOT/environments/vagrant/host-bin:$PATH"
  export VAGRANT_WSL_ENABLE_WINDOWS_ACCESS=1
  export INTERVIEW_SSH_KEY_DIR="$ROOT/.local/vagrant/ssh-keys"
  export INTERVIEW_WSL_HOST="$(ip -4 route show default | awk 'NR==1 {print $3}')"
  windows_home="$(cmd.exe /c 'echo %USERPROFILE%' 2>/dev/null | tr -d '\r')"
  windows_home="$(wslpath -u "$windows_home")"
  export VAGRANT_WSL_WINDOWS_ACCESS_USER_HOME_PATH="$windows_home"
  export VAGRANT_HOME="${VAGRANT_HOME:-$windows_home/.vagrant.d}"
  runtime="${LAB_VAGRANT_RUNTIME:-$windows_home/AppData/Local/InterviewLab/vagrant}"
else
  runtime="${LAB_VAGRANT_RUNTIME:-$ROOT/.local/vagrant/runtime}"
fi
if [[ "$action" == prepare ]]; then
  bash scripts/setup.sh
  exec bash environments/vagrant/setup.sh
fi
command -v vagrant >/dev/null || { echo 'Run ./scripts/lab.sh vagrant prepare first.' >&2; exit 1; }
runtime="$(realpath -m "$runtime")"
[[ "$runtime" != / && "$runtime" != "$ROOT" ]] || exit 1
marker="$runtime/.interview-lab-root"
assert_runtime() {
  [[ -f "$marker" && "$(cat "$marker")" == opensourceconsulting_interview-vagrant-v1 ]] || {
    echo 'Runtime not initialized or marker mismatch. Use vagrant up for a new lab.' >&2; exit 1;
  }
}
vg() { (cd "$runtime" && vagrant "$@"); }
stage() {
  if [[ -d "$runtime" && ! -f "$marker" ]] && [[ -n "$(find "$runtime" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
    echo 'Refusing a nonempty runtime without the lab marker.' >&2; exit 1
  fi
  mkdir -p "$runtime"
  if [[ -f "$marker" ]]; then assert_runtime; fi
  printf '%s\n' opensourceconsulting_interview-vagrant-v1 > "$marker"
  cp environments/vagrant/{Vagrantfile,lab.json} "$runtime/"
  mkdir -p "$runtime/scripts" "$runtime/.generated"
  cp environments/vagrant/provision/*.sh "$runtime/scripts/"
  .venv/bin/python scripts/stage.py vagrant --target "$runtime/payload"
  if [[ -n "${windows_home:-}" ]]; then
    # DrvFs permissions are Windows ACLs; restrict private keys to the signed-in user.
    sid="$(whoami.exe /user /fo csv /nh | tr -d '\r' | awk -F '"' '{print $4}')"
    [[ "$sid" == S-1-* ]] || exit 1
    icacls.exe "$(wslpath -w "$runtime/.generated")" /inheritance:r /grant:r "*$sid:(OI)(CI)F" >/dev/null
  fi
  key="$runtime/.generated/id_ed25519"
  if [[ -f "$key" && ! -f "$key.pub" || ! -f "$key" && -f "$key.pub" ]]; then
    echo 'Incomplete existing SSH key pair; restore it before continuing.' >&2; exit 1
  fi
  [[ -f "$key" ]] || ssh-keygen -q -t ed25519 -N '' -C interview-vagrant -f "$key"
}
sync_runtime() { stage; vg provision bastion --provision-with payload,refresh-payload; }
remote_python() {
  local command='/opt/interview/.venv/bin/python /opt/interview/service-proxy.py' arg
  for arg in "$@"; do printf -v command '%s %q' "$command" "$arg"; done
  vg ssh bastion -c "$command"
}
access() {
  mkdir -p "$ROOT/.local/vagrant/access"
  vg ssh bastion -c 'cat /home/vagrant/.local/share/interview-lab/web/web-access.json' > "$ROOT/.local/vagrant/access/web-access.json"
  vg ssh bastion -c 'cat /home/vagrant/.local/share/interview-lab/web/ca.crt' > "$ROOT/.local/vagrant/access/ca.crt"
  chmod 600 "$ROOT/.local/vagrant/access/"*
  echo 'Access details: .local/vagrant/access/web-access.json (passwords are not printed)'
}
case "$action" in
  up)
    stage; vg validate
    provision_pending="$runtime/.provision-pending"
    if [[ -n "${windows_home:-}" ]]; then
      for node in cp1 worker1 worker2 bastion; do
        [[ -f "$runtime/.vagrant/machines/$node/virtualbox/id" ]] || touch "$provision_pending"
      done
    fi
    if [[ -f "$provision_pending" ]]; then
      # 중간에 실패해도 표식을 남겨 다음 up에서 초기 준비를 재개한다.
      vg up --provider=virtualbox --no-parallel --provision
    else
      vg up --provider=virtualbox --no-parallel
    fi
    if [[ -n "${windows_home:-}" ]]; then
      python3 environments/vagrant/cpu-online.py "$runtime"
    fi
    rm -f -- "$provision_pending" ;;

  reload)
    assert_runtime; stage; vg validate
    if (( $# == 0 )); then set -- worker1 worker2; fi
    for node in "$@"; do
      vg reload "$node" --provision-with service-network
      if [[ -n "${windows_home:-}" ]]; then
        python3 environments/vagrant/cpu-online.py "$runtime" "$node"
      fi
    done ;;

  status) assert_runtime; vg status ;;
  ssh) assert_runtime; if (( $# )); then vg ssh "$@"; else vg ssh bastion; fi ;;
  halt) assert_runtime; vg halt ;;
  destroy)
    assert_runtime
    [[ "${1:-}" == --confirm-lab && $# == 1 ]] || { echo 'Back up data first, then use destroy --confirm-lab.' >&2; exit 2; }
    vg destroy --force ;;

  sync) assert_runtime; sync_runtime ;;
  cluster)
    assert_runtime; sync_runtime
    local_command='bash /opt/interview/cluster.sh'
    for arg in "$@"; do printf -v local_command '%s %q' "$local_command" "$arg"; done
    vg ssh bastion -c "$local_command" ;;
  bootstrap)
    assert_runtime; sync_runtime
    remote_python /opt/interview/platform/install.py
    remote_python /opt/interview/verify-lab.py --stage all --deep --wait 600
    access ;;
  publish) assert_runtime; sync_runtime; remote_python /opt/interview/resume/publish.py --replace ;;
  check)
    assert_runtime
    [[ $# == 0 || ( $# == 1 && "$1" == --deep ) ]] || exit 2
    remote_python /opt/interview/verify-lab.py --stage all "$@" ;;
  access) assert_runtime; access ;;
  trust-ca)
    assert_runtime; access
    if [[ -n "${windows_home:-}" ]]; then
      certutil.exe -user -addstore Root "$(wslpath -w "$ROOT/.local/vagrant/access/ca.crt")"
    else
      sudo install -m 644 .local/vagrant/access/ca.crt /usr/local/share/ca-certificates/interview-lab.crt
      sudo update-ca-certificates
    fi ;;
  *) echo "Unknown Vagrant command: $action" >&2; exit 2 ;;
esac
