// Node-RED settings for SmartAir (mounted into the container as /data/settings.js).
// credentialSecret: false keeps flows_cred.json as plain text, so it can hold
// ${NODERED_USER} and ${NODERED_PASS}. Node-RED fills these in from the
// container's environment (docker-compose.yml, values from .env), so no real
// password is stored in the repo.
module.exports = {
    flowFile: 'flows.json',
    credentialSecret: false,
    uiPort: process.env.PORT || 1880,
    flowFilePretty: true,
};
