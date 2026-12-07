# BashGraph shell integration. Source this file from an interactive Bash's .bashrc.
[[ $- == *i* && -t 1 ]] || return 0
[[ ${_BASHGRAPH_INSTALLED_PID-} != "$BASHPID" ]] || return 0
_BASHGRAPH_INSTALLED_PID=$BASHPID

# Only allow printable protocol characters, even if a hostname was configured oddly.
_bashgraph_host=${HOSTNAME:-unknown}
_bashgraph_host=${_bashgraph_host//[^a-zA-Z0-9._@:-]/_}
_bashgraph_user=${USER:-unknown}
_bashgraph_user=${_bashgraph_user//[^a-zA-Z0-9._@:-]/_}
_bashgraph_id="${_bashgraph_host}:${BASHPID}:${RANDOM}:${RANDOM}"

_bashgraph_emit() {
    local previous_status=$?
    printf '\033]777;BashGraph;%s;%s;%s;%s\007' \
        "$_bashgraph_id" "$_bashgraph_host" "$_bashgraph_user" "$_BASHGRAPH_INSTALLED_PID"
    return "$previous_status"
}

# An array preserves existing scalar or array-valued PROMPT_COMMAND entries.
PROMPT_COMMAND=(_bashgraph_emit "${PROMPT_COMMAND[@]}")

# Only ordinary interactive SSH logins are wrapped. More complex invocations
# are passed to SSH untouched, rather than guessing their meaning.
if [[ ${BASHGRAPH_AUTO_INSTALL-} == 1 ]] && ! declare -F ssh >/dev/null && ! alias ssh >/dev/null 2>&1; then
    _bashgraph_file=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/$(basename -- "${BASH_SOURCE[0]}")

    ssh() {
        local -a install_options=()
        local -a original=("$@")
        local arg destination= remaining=0 supported=1 session_dir status
        while (($#)); do
            arg=$1
            shift
            if [[ -n $destination ]]; then
                remaining=1
                break
            fi
            case $arg in
                -4|-6|-C|-A|-a) install_options+=("$arg") ;;
                -p|-i|-l|-J|-F)
                    if (($# == 0)); then supported=0; break; fi
                    install_options+=("$arg" "$1")
                    shift ;;
                -t|-tt) ;; # The installation itself does not need a PTY.
                --) if (($#)); then destination=$1; shift; else supported=0; fi ;;
                -*) supported=0; break ;;
                *) destination=$arg ;;
            esac
        done
        (($# == 0)) || remaining=1
        if ((supported && !remaining)) && [[ -n $destination && -r $_bashgraph_file ]]; then
            printf 'BashGraph: bereite temporäre Integration auf %s vor …\n' "$destination" >&2
            # The fixed installer reads the integration from stdin. It never
            # touches the target user's existing startup files.
            session_dir=$(command ssh "${install_options[@]}" -T -- "$destination" '
                umask 077
                dir=$(mktemp -d /tmp/bashgraph.XXXXXXXXXX) || exit 1
                if ! cat > "$dir/integration"; then rm -rf "$dir"; exit 1; fi
                cat > "$dir/rc" <<'\''BASHGRAPH_RC'\''
export BASHGRAPH_AUTO_INSTALL=1
source "$BASHGRAPH_SESSION_DIR/integration"
[[ ! -r ~/.bashrc ]] || source ~/.bashrc
# Use this session’s integration for subsequent SSH hops.
_bashgraph_file="$BASHGRAPH_SESSION_DIR/integration"
if ! declare -F bash >/dev/null && ! alias bash >/dev/null 2>&1; then
    bash() {
        if (($# == 0)); then
            command bash --rcfile "$BASHGRAPH_SESSION_DIR/rc" -i
        else
            command bash "$@"
        fi
    }
fi
BASHGRAPH_RC
                if [ $? -ne 0 ]; then rm -rf "$dir"; exit 1; fi
                printf "%s\n" "$dir"
            ' < "$_bashgraph_file")
            status=$?
            if ((status == 0)) && [[ $session_dir =~ ^/tmp/bashgraph\.[a-zA-Z0-9]{10}$ ]]; then
                # The wrapper owns only this private directory. Its EXIT trap
                # runs after the interactive Bash exits, before SSH disconnects.
                command ssh -tt "${original[@]}" "BASHGRAPH_SESSION_DIR=$session_dir bash -c 'trap '\''rm -rf -- \"\$BASHGRAPH_SESSION_DIR\"'\'' EXIT; bash --rcfile \"\$BASHGRAPH_SESSION_DIR/rc\" -i'"
                return $?
            fi
            printf 'BashGraph: temporäre Einrichtung fehlgeschlagen; SSH wird normal gestartet.\n' >&2
        fi
        command ssh "${original[@]}"
    }
fi