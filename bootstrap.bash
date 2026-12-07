# The initial Bash reads the user's usual configuration before adding BashGraph.
export BASHGRAPH_AUTO_INSTALL=1
[[ ! -r ~/.bashrc ]] || source ~/.bashrc
source "${BASHGRAPH_INTEGRATION:?}"