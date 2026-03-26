module.exports = {
  apps: [
    {
      name: "golden-heart",
      script: "service.py",
      interpreter: "/Users/cuishijie/delete/golden-heart/.venv/bin/python",
      cwd: "/Users/cuishijie/delete/golden-heart",
      env: {
        PORT: "5200",
        OPENCLAW_PUSH_URL: "http://localhost:5142/api/bots/push",
      },
      watch: false,
      autorestart: true,
      max_restarts: 10,
    },
    {
      name: "reddit-monitor",
      script: "social/reddit.py",
      args: 'monitor --keywords "character.ai,talkie,janitor ai,crushon ai,spicychat,candy.ai,moemate,polybuzz,joyland,emochi" --interval 3600 --limit 50',
      interpreter: "/Users/cuishijie/delete/golden-heart/.venv/bin/python",
      cwd: "/Users/cuishijie/delete/golden-heart",
      watch: false,
      autorestart: true,
      max_restarts: 5,
    },
  ],
};
