"""
STAFIM FLUX v5.0.0 — Couche accès données MySQL
buffered=True sur tous les cursors → évite "Unread result found"
"""

import mysql.connector
import json
from config import DB_CONFIG


def get_connection():
    return mysql.connector.connect(**DB_CONFIG)


# ════════════════════════════════════════════════════════
# ZONES
# ════════════════════════════════════════════════════════

def get_all_zones():
    conn = get_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("SELECT * FROM zones ORDER BY id")
    result = cursor.fetchall()
    conn.close()
    return result


def get_zone_by_id(zone_id):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("SELECT * FROM zones WHERE id = %s", (zone_id,))
    result = cursor.fetchone()
    conn.close()
    return result


def increment_zone_occupation(zone_id, delta=1):
    conn = get_connection()
    cursor = conn.cursor(buffered=True)
    cursor.execute(
        "UPDATE zones SET occupation_actuelle = GREATEST(0, occupation_actuelle + %s) WHERE id = %s",
        (delta, zone_id)
    )
    conn.commit()
    conn.close()


def decrement_zone_occupation(zone_id, delta=1):
    conn = get_connection()
    cursor = conn.cursor(buffered=True)
    cursor.execute(
        "UPDATE zones SET occupation_actuelle = GREATEST(0, occupation_actuelle - %s) WHERE id = %s",
        (delta, zone_id)
    )
    conn.commit()
    conn.close()


# ════════════════════════════════════════════════════════
# LECTEURS RFID
# ════════════════════════════════════════════════════════

def get_reader_by_code(code_lecteur):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT l.*, z.code_zone, z.nom_zone, z.capacite,
               z.occupation_actuelle, z.temps_limite_minutes
        FROM lecteurs_rfid l
        LEFT JOIN zones z ON l.zone_id = z.id
        WHERE l.code_lecteur = %s
    """, (code_lecteur,))
    result = cursor.fetchone()
    conn.close()
    return result


def get_all_readers():
    conn = get_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT l.*, z.code_zone, z.nom_zone
        FROM lecteurs_rfid l
        LEFT JOIN zones z ON l.zone_id = z.id
        ORDER BY l.id
    """)
    result = cursor.fetchall()
    conn.close()
    return result


# ════════════════════════════════════════════════════════
# TAGS RFID
# ════════════════════════════════════════════════════════

def get_tag_by_code(code_tag):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT t.*, v.plaque, v.client_nom, v.zone_actuelle
        FROM tags_rfid t
        LEFT JOIN vehicules v ON t.vehicule_id = v.id
        WHERE t.code_tag = %s
    """, (code_tag,))
    result = cursor.fetchone()
    conn.close()
    return result


def get_free_tags():
    conn = get_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("SELECT * FROM tags_rfid WHERE statut = 'libre' ORDER BY code_tag")
    result = cursor.fetchall()
    conn.close()
    return result


def get_all_tags():
    conn = get_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT t.*, v.plaque, v.client_nom
        FROM tags_rfid t
        LEFT JOIN vehicules v ON t.vehicule_id = v.id
        ORDER BY t.code_tag
    """)
    result = cursor.fetchall()
    conn.close()
    return result


def assign_tag(code_tag, vehicule_id, assigne_par=None):
    conn = get_connection()
    cursor = conn.cursor(buffered=True)
    cursor.execute("""
        UPDATE tags_rfid
        SET statut = 'assigne', vehicule_id = %s,
            assigne_le = NOW(), assigne_par = %s
        WHERE code_tag = %s AND statut = 'libre'
    """, (vehicule_id, assigne_par, code_tag))
    conn.commit()
    updated = cursor.rowcount > 0
    conn.close()
    return updated


def release_tag(code_tag):
    conn = get_connection()
    cursor = conn.cursor(buffered=True)
    cursor.execute("""
        UPDATE tags_rfid
        SET statut = 'libre', vehicule_id = NULL,
            assigne_le = NULL, assigne_par = NULL
        WHERE code_tag = %s
    """, (code_tag,))
    conn.commit()
    updated = cursor.rowcount > 0
    conn.close()
    return updated


# ════════════════════════════════════════════════════════
# VÉHICULES
# ════════════════════════════════════════════════════════

def get_vehicle_by_id(vehicule_id):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT v.*, z.code_zone, z.nom_zone, t.code_tag
        FROM vehicules v
        LEFT JOIN zones z ON v.zone_actuelle = z.id
        LEFT JOIN tags_rfid t ON t.vehicule_id = v.id AND t.statut = 'assigne'
        WHERE v.id = %s
    """, (vehicule_id,))
    result = cursor.fetchone()
    conn.close()
    return result


def get_all_vehicles():
    conn = get_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT v.id, v.plaque, v.marque, v.modele, v.client_nom,
               v.client_telephone, v.statut, v.date_premiere_entree,
               z.code_zone, z.nom_zone, t.code_tag
        FROM vehicules v
        LEFT JOIN zones z ON v.zone_actuelle = z.id
        LEFT JOIN tags_rfid t ON t.vehicule_id = v.id AND t.statut = 'assigne'
        ORDER BY v.date_premiere_entree DESC
    """)
    result = cursor.fetchall()
    conn.close()
    return result


def get_vehicles_in_zone(zone_id):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT v.id, v.plaque, v.marque, v.modele,
               v.client_nom, v.client_telephone,
               t.code_tag,
               TIMESTAMPDIFF(MINUTE, v.created_at, NOW()) AS minutes_dans_zone
        FROM vehicules v
        LEFT JOIN tags_rfid t ON t.vehicule_id = v.id AND t.statut = 'assigne'
        WHERE v.zone_actuelle = %s
    """, (zone_id,))
    result = cursor.fetchall()
    conn.close()
    return result


def create_vehicle(plaque, marque=None, modele=None,
                   client_nom=None, client_telephone=None):
    conn = get_connection()
    cursor = conn.cursor(buffered=True)
    cursor.execute("""
        INSERT INTO vehicules (plaque, marque, modele, client_nom, client_telephone)
        VALUES (%s, %s, %s, %s, %s)
    """, (plaque, marque, modele, client_nom, client_telephone))
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()
    return new_id


def update_vehicle_zone(vehicule_id, zone_id, statut="en_zone"):
    conn = get_connection()
    cursor = conn.cursor(buffered=True)
    cursor.execute(
        "UPDATE vehicules SET zone_actuelle = %s, statut = %s WHERE id = %s",
        (zone_id, statut, vehicule_id)
    )
    conn.commit()
    conn.close()


# ════════════════════════════════════════════════════════
# DÉTECTIONS
# ════════════════════════════════════════════════════════

def insert_detection(lecteur_id, tag_detecte, vehicule_id=None):
    conn = get_connection()
    cursor = conn.cursor(buffered=True)
    cursor.execute(
        "INSERT INTO detections (lecteur_id, tag_detecte, vehicule_id) VALUES (%s, %s, %s)",
        (lecteur_id, tag_detecte, vehicule_id)
    )
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()
    return new_id


# ════════════════════════════════════════════════════════
# MOUVEMENTS
# ════════════════════════════════════════════════════════

def insert_movement(vehicule_id, zone_depart, zone_arrivee,
                    lecteur_id, detection_id, duree_minutes=None):
    conn = get_connection()
    cursor = conn.cursor(buffered=True)
    cursor.execute("""
        INSERT INTO mouvements
            (vehicule_id, zone_depart, zone_arrivee,
             lecteur_id, detection_id, duree_minutes)
        VALUES (%s, %s, %s, %s, %s, %s)
    """, (vehicule_id, zone_depart, zone_arrivee,
          lecteur_id, detection_id, duree_minutes))
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()
    return new_id


def get_vehicle_movements(vehicule_id, limit=20):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT m.id, m.date_entree, m.date_sortie, m.duree_minutes, m.statut,
               zd.code_zone AS zone_depart,
               za.code_zone AS zone_arrivee,
               za.nom_zone,
               l.code_lecteur
        FROM mouvements m
        LEFT JOIN zones zd ON m.zone_depart = zd.id
        LEFT JOIN zones za ON m.zone_arrivee = za.id
        LEFT JOIN lecteurs_rfid l ON m.lecteur_id = l.id
        WHERE m.vehicule_id = %s
        ORDER BY m.date_entree DESC
        LIMIT %s
    """, (vehicule_id, limit))
    result = cursor.fetchall()
    conn.close()
    return result


def get_last_movement(vehicule_id):
    rows = get_vehicle_movements(vehicule_id, limit=1)
    return rows[0] if rows else None


def get_recent_movements(limit=50):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT m.*, v.plaque, z2.code_zone AS zone_arrivee_code
        FROM mouvements m
        LEFT JOIN vehicules v ON m.vehicule_id = v.id
        LEFT JOIN zones z2 ON m.zone_arrivee = z2.id
        ORDER BY m.date_entree DESC LIMIT %s
    """, (limit,))
    result = cursor.fetchall()
    conn.close()
    return result


# ════════════════════════════════════════════════════════
# ALERTES
# ════════════════════════════════════════════════════════

def insert_alert(vehicule_id, zone_id, type_alerte, niveau, message):
    conn = get_connection()
    cursor = conn.cursor(buffered=True)
    cursor.execute("""
        INSERT INTO alertes (vehicule_id, zone_id, type_alerte, niveau, message)
        VALUES (%s, %s, %s, %s, %s)
    """, (vehicule_id, zone_id, type_alerte, niveau, message))
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()
    return new_id


def get_active_alerts(vehicule_id=None):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    if vehicule_id:
        cursor.execute("""
            SELECT a.*, v.plaque, z.code_zone
            FROM alertes a
            LEFT JOIN vehicules v ON a.vehicule_id = v.id
            LEFT JOIN zones z ON a.zone_id = z.id
            WHERE a.statut = 'active' AND a.vehicule_id = %s
            ORDER BY FIELD(a.niveau,'critique','warning','info'), a.created_at DESC
        """, (vehicule_id,))
    else:
        cursor.execute("""
            SELECT a.*, v.plaque, z.code_zone
            FROM alertes a
            LEFT JOIN vehicules v ON a.vehicule_id = v.id
            LEFT JOIN zones z ON a.zone_id = z.id
            WHERE a.statut = 'active'
            ORDER BY FIELD(a.niveau,'critique','warning','info'), a.created_at DESC
        """)
    result = cursor.fetchall()
    conn.close()
    return result


def resolve_alert(alert_id, resolu_par=None):
    conn = get_connection()
    cursor = conn.cursor(buffered=True)
    cursor.execute("""
        UPDATE alertes
        SET statut = 'resolue', date_resolution = NOW(), resolu_par = %s
        WHERE id = %s
    """, (resolu_par, alert_id))
    conn.commit()
    updated = cursor.rowcount > 0
    conn.close()
    return updated


def clear_all_alerts():
    conn = get_connection()
    cursor = conn.cursor(buffered=True)
    cursor.execute(
        "UPDATE alertes SET statut = 'resolue', date_resolution = NOW() WHERE statut = 'active'"
    )
    conn.commit()
    conn.close()


# ════════════════════════════════════════════════════════
# DASHBOARD
# ════════════════════════════════════════════════════════

def get_dashboard_counts():
    conn = get_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("SELECT COALESCE(SUM(occupation_actuelle), 0) AS total FROM zones")
    vehicles = cursor.fetchone()["total"]
    cursor.execute("SELECT COUNT(*) AS total FROM alertes WHERE statut = 'active'")
    alerts = cursor.fetchone()["total"]
    cursor.execute("SELECT COUNT(*) AS total FROM tags_rfid WHERE statut = 'libre'")
    tags = cursor.fetchone()["total"]
    conn.close()
    return vehicles, alerts, tags


# ════════════════════════════════════════════════════════
# RÉSEAU STAFIM — Multi-sites MQTT
# ════════════════════════════════════════════════════════

def init_stafim_network(sites_list):
    conn = get_connection()
    cursor = conn.cursor(buffered=True)
    for site in sites_list:
        cursor.execute("""
            INSERT IGNORE INTO stafim_network
                (stafim_id, nom, ville, adresse, telephone,
                 latitude, longitude, total_places_libres, statut, last_seen)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 0, 'hors_ligne', NULL)
        """, (
            site['stafim_id'], site['nom'], site['ville'],
            site.get('adresse', ''), site.get('telephone', ''),
            site.get('latitude', 0), site.get('longitude', 0)
        ))
    conn.commit()
    conn.close()
    print(f"[NETWORK] {len(sites_list)} sites initialisés en DB")


def upsert_stafim_network(data: dict):
    conn = get_connection()
    cursor = conn.cursor(buffered=True)
    zones_json = json.dumps(data.get('zones', []))
    cursor.execute("""
        INSERT INTO stafim_network
            (stafim_id, nom, ville, latitude, longitude,
             total_places_libres, statut, zones_json, last_seen)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())
        ON DUPLICATE KEY UPDATE
            nom                 = VALUES(nom),
            ville               = VALUES(ville),
            latitude            = VALUES(latitude),
            longitude           = VALUES(longitude),
            total_places_libres = VALUES(total_places_libres),
            statut              = VALUES(statut),
            zones_json          = VALUES(zones_json),
            last_seen           = NOW()
    """, (
        data.get('stafim_id'), data.get('nom', ''),
        data.get('ville', ''), data.get('latitude', 0),
        data.get('longitude', 0), data.get('total_places_libres', 0),
        data.get('statut', 'hors_ligne'), zones_json
    ))
    conn.commit()
    conn.close()


def get_stafim_network():
    conn = get_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT stafim_id, nom, ville, adresse, telephone,
               latitude, longitude, total_places_libres, statut,
               zones_json, last_seen,
               CASE
                   WHEN last_seen IS NULL THEN 'hors_ligne'
                   WHEN TIMESTAMPDIFF(MINUTE, last_seen, NOW()) > 2 THEN 'hors_ligne'
                   ELSE statut
               END AS statut_reel
        FROM stafim_network
        ORDER BY ville, nom
    """)
    result = cursor.fetchall()
    conn.close()
    for row in result:
        try:
            row['zones'] = json.loads(row['zones_json'] or '[]')
        except:
            row['zones'] = []
        row.pop('zones_json', None)
        if row.get('last_seen'):
            row['last_seen'] = str(row['last_seen'])
    return result


def get_available_stafim(exclude_id=None):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT stafim_id, nom, ville, adresse, telephone,
               latitude, longitude, total_places_libres, statut, zones_json, last_seen
        FROM stafim_network
        WHERE stafim_id != %s
        AND total_places_libres > 0
        AND statut != 'hors_ligne'
        AND last_seen IS NOT NULL
        AND TIMESTAMPDIFF(MINUTE, last_seen, NOW()) <= 2
        ORDER BY total_places_libres DESC
    """, (exclude_id or '',))
    result = cursor.fetchall()
    conn.close()
    for row in result:
        try:
            row['zones'] = json.loads(row['zones_json'] or '[]')
        except:
            row['zones'] = []
        row.pop('zones_json', None)
        if row.get('last_seen'):
            row['last_seen'] = str(row['last_seen'])
    return result