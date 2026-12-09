// Replaced by deploy/create_website.sh for production uploads.
// Localhost is detected below, so this value is not used during laptop development.
const DEPLOY_URL = "__EQUIPMENT_API_URL__";

const API_BASE =
  location.hostname === "127.0.0.1" || location.hostname === "localhost"
    ? "http://127.0.0.1:5000"
    : DEPLOY_URL;