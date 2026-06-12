"""
STAFIM FLUX v5.0.0 — Configuration centrale
À modifier UNE SEULE FOIS à l'installation.
"""

# ═══ BASE DE DONNÉES MySQL ═══
DB_CONFIG = {
    "host":     "localhost",
    "port":     3306,
    "user":     "root",
    "password": "",
    "database": "stafim_rfid",
}

# ═══ IDENTITÉ DE CE SITE ═══
STAFIM_CONFIG = {
    "stafim_id": "TUNIS_001",
    "nom":       "STAFIM Tunis — Cité El Khadhra",
    "ville":     "Tunis",
    "adresse":   "85 Avenue Louis Braille, 1003 Cité El Khadhra, Tunis",
    "telephone": "+216 70 019 851",
    "latitude":  36.8284,
    "longitude": 10.1891,
}

# ═══ BROKER MQTT ═══
MQTT_CONFIG = {
    "broker":           "broker.hivemq.com",
    "port":             1883,
    "publish_interval": 30,
    "topic_status":     f"stafim/{STAFIM_CONFIG['stafim_id']}/status",
    "topic_alert":      f"stafim/{STAFIM_CONFIG['stafim_id']}/alert",
    "topic_subscribe":  "stafim/+/status",
}

# ═══ RÉSEAU STAFIM TUNISIE ═══
STAFIM_NETWORK = [
    {
        "stafim_id": "TUNIS_001",
        "nom":       "STAFIM Tunis — Cité El Khadhra",
        "ville":     "Tunis",
        "adresse":   "85 Avenue Louis Braille, 1003 Cité El Khadhra",
        "telephone": "+216 70 019 851",
        "latitude":  36.8284,
        "longitude": 10.1891,
    },
    {
        "stafim_id": "SFAX_001",
        "nom":       "STAFIM Sfax",
        "ville":     "Sfax",
        "adresse":   "Route de Tunis, Sfax",
        "telephone": "+216 74 000 001",
        "latitude":  34.7397,
        "longitude": 10.7600,
    },
    {
        "stafim_id": "SOUSSE_001",
        "nom":       "STAFIM Sousse",
        "ville":     "Sousse",
        "adresse":   "Boulevard 14 Janvier, Sousse",
        "telephone": "+216 73 000 001",
        "latitude":  35.8245,
        "longitude": 10.6346,
    },
    {
        "stafim_id": "BIZERTE_001",
        "nom":       "STAFIM Bizerte",
        "ville":     "Bizerte",
        "adresse":   "Avenue Habib Bourguiba, Bizerte",
        "telephone": "+216 72 000 001",
        "latitude":  37.2744,
        "longitude": 9.8739,
    },
    {
        "stafim_id": "NABEUL_001",
        "nom":       "STAFIM Nabeul",
        "ville":     "Nabeul",
        "adresse":   "Avenue Habib Bourguiba, Nabeul",
        "telephone": "+216 72 000 002",
        "latitude":  36.4513,
        "longitude": 10.7352,
    },
]