"""
STAFIM FLUX v5.0.0 — Backend FastAPI
Workflow complet :
  ASSIGN → Z1_ENTREE → Z2_ENTREE → Z3_ENTREE → Z1_ENTREE (retour) → Z1_SORTIE
"""

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from datetime import datetime
from typing import Optional
import database as db
import os, json, threading

from config import STAFIM_CONFIG, MQTT_CONFIG, STAFIM_NETWORK

try:
    import paho.mqtt.client as mqtt
    MQTT_AVAILABLE = True
except ImportError:
    MQTT_AVAILABLE = False
    print("⚠️  paho-mqtt non installé : pip install paho-mqtt --break-system-packages")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

app = FastAPI(title="STAFIM FLUX API", version="5.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

# ═══ MODÈLES ═══
class AssignTagData(BaseModel):
    code_tag: str
    plaque: str
    marque: Optional[str] = None
    modele: Optional[str] = None
    client_nom: Optional[str] = None
    client_telephone: Optional[str] = None

class AIRequest(BaseModel):
    mode: str
    zone_id: Optional[int] = None
    zone_name: Optional[str] = None
    occupation: Optional[int] = 0
    capacite: Optional[int] = 1

class AlertResolveRequest(BaseModel):
    alert_id: int

# ═══ MQTT ═══
mqtt_client = None
mqtt_connected = False

def publish_my_status_sync():
    """Publie l'état de ce site sur HiveMQ + met à jour la DB locale."""
    global mqtt_client, mqtt_connected
    try:
        zones = db.get_all_zones()
        total_libres = sum(max(0, z['capacite'] - z['occupation_actuelle']) for z in zones)
        statut = "plein" if total_libres == 0 else \
                 "charge" if total_libres <= 5 else "disponible"
        payload = {
            "stafim_id":           STAFIM_CONFIG['stafim_id'],
            "nom":                 STAFIM_CONFIG['nom'],
            "ville":               STAFIM_CONFIG['ville'],
            "latitude":            STAFIM_CONFIG['latitude'],
            "longitude":           STAFIM_CONFIG['longitude'],
            "timestamp":           datetime.now().isoformat(),
            "total_places_libres": total_libres,
            "statut":              statut,
            "zones": [{
                "code":         z['code_zone'],
                "nom":          z.get('nom_zone', ''),
                "occupation":   z['occupation_actuelle'],
                "capacite":     z['capacite'],
                "places_libres": max(0, z['capacite'] - z['occupation_actuelle'])
            } for z in zones]
        }
        # Mettre à jour notre propre entrée en DB
        db.upsert_stafim_network(payload)
        # Publier sur MQTT
        if mqtt_client and mqtt_connected:
            mqtt_client.publish(MQTT_CONFIG['topic_status'], json.dumps(payload), qos=1)
            print(f"[MQTT] 📤 Publié — {statut} ({total_libres} places libres)")
            if statut == "plein":
                mqtt_client.publish(MQTT_CONFIG['topic_alert'],
                    json.dumps({"stafim_id": STAFIM_CONFIG['stafim_id'],
                                "message": "Toutes les zones sont pleines",
                                "timestamp": datetime.now().isoformat()}), qos=1)
    except Exception as e:
        print(f"[MQTT] ❌ Erreur publication : {e}")


def on_mqtt_connect(client, userdata, flags, rc):
    global mqtt_connected
    if rc == 0:
        mqtt_connected = True
        print(f"[MQTT] ✅ Connecté au broker {MQTT_CONFIG['broker']}")
        client.subscribe(MQTT_CONFIG["topic_subscribe"])
        print(f"[MQTT] 📡 Abonné au topic : {MQTT_CONFIG['topic_subscribe']}")
        threading.Thread(target=publish_my_status_sync, daemon=True).start()
    else:
        mqtt_connected = False
        print(f"[MQTT] ❌ Échec connexion (code {rc})")


def on_mqtt_disconnect(client, userdata, rc):
    global mqtt_connected
    mqtt_connected = False
    print(f"[MQTT] ⚠️  Déconnecté (code {rc}) — reconnexion...")


def on_mqtt_message(client, userdata, msg):
    try:
        payload = json.loads(msg.payload.decode('utf-8'))
        sender_id = payload.get('stafim_id', '')
        if sender_id == STAFIM_CONFIG['stafim_id']:
            return
        print(f"[MQTT] 📩 Reçu de {sender_id} — {payload.get('total_places_libres',0)} places")
        db.upsert_stafim_network(payload)
    except Exception as e:
        print(f"[MQTT] ❌ Erreur message : {e}")


def publish_loop():
    import time
    while True:
        time.sleep(MQTT_CONFIG.get('publish_interval', 30))
        publish_my_status_sync()


def start_mqtt():
    global mqtt_client
    if not MQTT_AVAILABLE:
        return
    try:
        client_id = f"stafim_{STAFIM_CONFIG['stafim_id']}_{os.getpid()}"
        mqtt_client = mqtt.Client(client_id=client_id)
        mqtt_client.on_connect    = on_mqtt_connect
        mqtt_client.on_disconnect = on_mqtt_disconnect
        mqtt_client.on_message    = on_mqtt_message
        mqtt_client.reconnect_delay_set(min_delay=1, max_delay=30)
        print(f"[MQTT] 🔌 Connexion à {MQTT_CONFIG['broker']}:{MQTT_CONFIG['port']}...")
        mqtt_client.connect(MQTT_CONFIG['broker'], MQTT_CONFIG['port'], keepalive=60)
        mqtt_client.loop_start()
        threading.Thread(target=publish_loop, daemon=True).start()
    except Exception as e:
        print(f"[MQTT] ❌ Impossible de démarrer MQTT : {e}")


@app.on_event("startup")
async def startup():
    print(f"\n{'='*60}")
    print(f"  STAFIM FLUX v5.0.0 — {STAFIM_CONFIG['stafim_id']}")
    print(f"  {STAFIM_CONFIG['nom']} — {STAFIM_CONFIG['ville']}")
    print(f"{'='*60}\n")
    try:
        db.init_stafim_network(STAFIM_NETWORK)
    except Exception as e:
        print(f"[STARTUP] ⚠️  Init réseau : {e}")
    threading.Thread(target=start_mqtt, daemon=True).start()


@app.on_event("shutdown")
async def shutdown():
    global mqtt_client
    if mqtt_client:
        mqtt_client.loop_stop()
        mqtt_client.disconnect()


# ═══ HEALTH ═══
@app.get("/")
def root():
    return {"status": "running", "version": "5.0.0",
            "site": STAFIM_CONFIG['stafim_id'],
            "mqtt_connected": mqtt_connected}

# ═══ DASHBOARD ═══
@app.get("/dashboard")
async def get_dashboard():
    try:
        vehicles, alerts, tags = db.get_dashboard_counts()
        zones = db.get_all_zones()
        return {"vehiculesEnZone": vehicles, "alertesActives": alerts,
                "tagsLibres": tags, "zones": zones}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ═══ ZONES ═══
@app.get("/zones")
async def list_zones(): return db.get_all_zones()

@app.get("/zones/{zone_id}")
async def get_zone(zone_id: int): return db.get_zone_by_id(zone_id)

@app.get("/zones/{zone_id}/vehicles")
async def get_zone_vehicles(zone_id: int):
    try:
        return {"vehicles": db.get_vehicles_in_zone(zone_id)}
    except:
        return {"vehicles": []}

# ═══ VÉHICULES ═══
@app.get("/vehicles")
async def list_vehicles(): return db.get_all_vehicles()

@app.get("/vehicles/{vehicle_id}")
async def get_vehicle(vehicle_id: int): return db.get_vehicle_by_id(vehicle_id)

@app.get("/vehicles/{vehicle_id}/movements")
async def get_movements(vehicle_id: int):
    return {"movements": db.get_vehicle_movements(vehicle_id, limit=50)}

# ═══ TAGS ═══
@app.get("/tags")
async def list_tags(): return db.get_all_tags()

@app.get("/tags/free")
async def list_free_tags(): return db.get_free_tags()

@app.get("/tags/{code_tag}")
async def get_tag(code_tag: str):
    tag = db.get_tag_by_code(code_tag)
    if not tag:
        raise HTTPException(status_code=404, detail="Tag not found")
    return tag

@app.post("/tags/add")
async def add_tag(data: dict):
    try:
        code_tag = data.get("code_tag", "").strip().upper()
        if not code_tag:
            raise HTTPException(status_code=400, detail="code_tag requis")
        conn = db.get_connection()
        cursor = conn.cursor(dictionary=True, buffered=True)
        cursor.execute("SELECT * FROM tags_rfid WHERE code_tag = %s", (code_tag,))
        if cursor.fetchone():
            conn.close()
            return {"status": "exists", "code_tag": code_tag}
        cursor.execute("INSERT INTO tags_rfid (code_tag, statut) VALUES (%s, 'libre')", (code_tag,))
        conn.commit()
        conn.close()
        return {"status": "added", "code_tag": code_tag}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/tags/assign")
async def assign_tag(data: AssignTagData):
    try:
        conn = db.get_connection()
        cursor = conn.cursor(dictionary=True, buffered=True)
        cursor.execute("SELECT * FROM tags_rfid WHERE code_tag = %s", (data.code_tag,))
        tag = cursor.fetchone()
        if not tag:
            cursor.execute("INSERT INTO tags_rfid (code_tag, statut) VALUES (%s, 'libre')", (data.code_tag,))
            conn.commit()
            cursor.execute("SELECT * FROM tags_rfid WHERE code_tag = %s", (data.code_tag,))
            tag = cursor.fetchone()
        if tag and tag.get('statut') == 'assigne' and tag.get('vehicule_id'):
            cursor.execute("SELECT plaque FROM vehicules WHERE id = %s", (tag['vehicule_id'],))
            existing = cursor.fetchone()
            existing_plaque = existing['plaque'] if existing else '?'
            if existing_plaque != data.plaque:
                conn.close()
                return {"status": "already_assigned",
                        "detail": f"Tag déjà assigné à {existing_plaque}",
                        "assigned_to": existing_plaque}
        cursor.execute("""
            INSERT INTO vehicules (plaque, marque, modele, client_nom, client_telephone, statut, date_premiere_entree)
            VALUES (%s, %s, %s, %s, %s, 'en_attente', NOW())
            ON DUPLICATE KEY UPDATE
                marque=VALUES(marque), modele=VALUES(modele),
                client_nom=VALUES(client_nom), client_telephone=VALUES(client_telephone)
        """, (data.plaque, data.marque, data.modele, data.client_nom, data.client_telephone))
        cursor.execute("SELECT id FROM vehicules WHERE plaque = %s", (data.plaque,))
        vehicule_id = cursor.fetchone()['id']
        cursor.execute("UPDATE tags_rfid SET vehicule_id = %s, statut = 'assigne' WHERE code_tag = %s",
                       (vehicule_id, data.code_tag))
        conn.commit()
        conn.close()
        print(f"[ASSIGN] {data.code_tag} → {data.plaque}")
        return {"status": "assigne", "code_tag": data.code_tag,
                "plaque": data.plaque, "vehicule_id": vehicule_id}
    except HTTPException:
        raise
    except Exception as e:
        print(f"Assign error: {e}")
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/tags/release")
async def release_tag(data: dict):
    try:
        code_tag = data.get("code_tag")
        conn = db.get_connection()
        cursor = conn.cursor(buffered=True)
        cursor.execute("UPDATE tags_rfid SET vehicule_id = NULL, statut = 'libre' WHERE code_tag = %s", (code_tag,))
        conn.commit()
        conn.close()
        return {"status": "libre", "code_tag": code_tag}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# ═══════════════════════════════════════════════════════
# DÉTECTION RFID — WORKFLOW COMPLET
#
# Parcours véhicule :
#   ASSIGN → Z1_ENTREE → Z2_ENTREE → Z3_ENTREE
#          → Z1_ENTREE (retour) → Z1_SORTIE (sortie définitive)
# ═══════════════════════════════════════════════════════

@app.post("/detection/rfid")
async def process_rfid(request: Request):
    body = await request.json()
    print(f"[RFID] Body reçu: {body}")

    code_lecteur = body.get("code_lecteur") or body.get("lecteur")
    code_tag     = body.get("code_tag") or body.get("tag_detecte") or body.get("tag")

    if not code_lecteur or not code_tag:
        raise HTTPException(status_code=400, detail=f"Champs manquants: {list(body.keys())}")

    try:
        lecteur = db.get_reader_by_code(code_lecteur)
        if not lecteur:
            raise HTTPException(status_code=404, detail=f"Reader not found: {code_lecteur}")

        # ── CAS 1 : RFID_ASSIGN ──────────────────────────────
        # Réception administrative : enregistre le tag, pas de zone
        if code_lecteur == "RFID_ASSIGN" or lecteur.get('type_lecteur') == 'assignation':
            tag = db.get_tag_by_code(code_tag)
            if not tag:
                conn = db.get_connection()
                cur  = conn.cursor(buffered=True)
                cur.execute("INSERT IGNORE INTO tags_rfid (code_tag, statut) VALUES (%s, 'libre')", (code_tag,))
                conn.commit()
                conn.close()
                print(f"[ASSIGN] Tag auto-créé : {code_tag}")
            detection_id = db.insert_detection(lecteur['id'], code_tag, None)
            return {"status": "success", "type": "tag_scanned",
                    "code_tag": code_tag, "detection_id": detection_id}

        # ── Vérifications tag ─────────────────────────────────
        tag = db.get_tag_by_code(code_tag)
        if not tag:
            conn = db.get_connection()
            cur  = conn.cursor(buffered=True)
            cur.execute("INSERT IGNORE INTO tags_rfid (code_tag, statut) VALUES (%s, 'libre')", (code_tag,))
            conn.commit()
            conn.close()
            tag = db.get_tag_by_code(code_tag)

        vehicule_id = tag.get('vehicule_id')
        if not vehicule_id:
            return {"status": "tag_not_assigned",
                    "message": f"Tag {code_tag} non assigné — assignez-le d'abord",
                    "code_tag": code_tag}

        zone_id   = lecteur['zone_id']
        is_exit   = "SORTIE" in code_lecteur.upper() or \
                    lecteur.get('type_lecteur') == 'sortie'

        vehicle = db.get_vehicle_by_id(vehicule_id)

        # ── CAS 2 : SORTIE DÉFINITIVE (Z1_SORTIE) ────────────
        # Véhicule quitte le site définitivement
        if is_exit:
            last_movement = db.get_last_movement(vehicule_id)
            duree = None
            if last_movement and last_movement.get('date_entree'):
                try:
                    delta = datetime.now() - last_movement['date_entree']
                    duree = int(delta.total_seconds() / 60)
                except: pass
            detection_id = db.insert_detection(lecteur['id'], code_tag, vehicule_id)
            db.decrement_zone_occupation(zone_id, 1)
            db.update_vehicle_zone(vehicule_id, None, statut="sorti")
            print(f"[RFID] SORTIE DÉFINITIVE — {vehicle.get('plaque','?')} — {duree} min")
            zone_info = db.get_zone_by_id(zone_id)
            threading.Thread(target=publish_my_status_sync, daemon=True).start()
            return {
                "status": "success", "type": "sortie_definitive",
                "detection_id": detection_id,
                "vehicule": {"id": vehicule_id, "plaque": vehicle.get('plaque','?')},
                "zone": {"id": zone_id, "code": lecteur['code_zone'],
                         "nom": zone_info['nom_zone'],
                         "occupation": zone_info['occupation_actuelle']},
                "duree_minutes": duree,
                "message": "Véhicule sorti définitivement du site"
            }

        # ── CAS 3 : DOUBLON (véhicule déjà dans cette zone) ──
        zone_actuelle = vehicle.get('zone_actuelle') if vehicle else None
        if str(zone_actuelle) == str(zone_id):
            zone_info = db.get_zone_by_id(zone_id)
            print(f"[RFID] Doublon ignoré — {vehicle.get('plaque','?')} déjà en zone {zone_id}")
            return {"status": "already_in_zone", "type": "duplicate",
                    "vehicule": {"plaque": vehicle.get('plaque','?')},
                    "zone": {"id": zone_id, "nom": zone_info['nom_zone']},
                    "message": "Véhicule déjà dans cette zone — scan ignoré"}

        # ── CAS 4 : ENTRÉE / TRANSFERT INTER-ZONE ────────────
        # Gère aussi le RETOUR Z3 → Z1 avant sortie définitive
        if zone_actuelle and str(zone_actuelle) != str(zone_id):
            db.decrement_zone_occupation(int(zone_actuelle), 1)
            print(f"[RFID] Transfert: zone {zone_actuelle} → zone {zone_id}")

        detection_id  = db.insert_detection(lecteur['id'], code_tag, vehicule_id)
        last_movement = db.get_last_movement(vehicule_id)
        zone_depart   = None
        duree         = None

        if last_movement and last_movement.get('zone_arrivee'):
            zone_check = db.get_zone_by_id(last_movement['zone_arrivee'])
            if zone_check:
                zone_depart = last_movement['zone_arrivee']
            if last_movement.get('date_entree'):
                try:
                    delta = datetime.now() - last_movement['date_entree']
                    duree = int(delta.total_seconds() / 60)
                except: pass

        mouvement_id = db.insert_movement(vehicule_id, zone_depart, zone_id,
                                          lecteur['id'], detection_id, duree)
        db.update_vehicle_zone(vehicule_id, zone_id)
        db.increment_zone_occupation(zone_id, 1)

        zone_info = db.get_zone_by_id(zone_id)
        alerts_to_create = []

        if zone_info['occupation_actuelle'] > zone_info['capacite']:
            alerts_to_create.append({
                'type': 'CAPACITE_DEPASSEE', 'niveau': 'critique',
                'message': f"Zone {zone_info['nom_zone']} saturée ({zone_info['occupation_actuelle']}/{zone_info['capacite']})"
            })
        if zone_depart == 1 and duree and zone_info.get('temps_limite_minutes'):
            if duree > zone_info['temps_limite_minutes']:
                alerts_to_create.append({
                    'type': 'TIMEOUT_Z1', 'niveau': 'warning',
                    'message': f"Véhicule {vehicle.get('plaque','?')} bloqué en Z1 ({duree} min)"
                })
        for alert in alerts_to_create:
            db.insert_alert(vehicule_id, zone_id, alert['type'], alert['niveau'], alert['message'])

        # Déterminer le type de mouvement pour le log
        if zone_id == 1 and zone_depart and zone_depart == 3:
            move_type = "retour_z1"
            print(f"[RFID] RETOUR Z3→Z1 — {vehicle.get('plaque','?')}")
        else:
            move_type = "entree"
            print(f"[RFID] ENTREE {code_lecteur} — {vehicle.get('plaque','?')} → zone {zone_id}")

        threading.Thread(target=publish_my_status_sync, daemon=True).start()

        return {
            "status": "success", "type": move_type,
            "detection_id": detection_id, "mouvement_id": mouvement_id,
            "vehicule": {"id": vehicule_id, "plaque": vehicle.get('plaque','?'),
                         "marque": vehicle.get('marque', '')},
            "zone": {"id": zone_id, "code": lecteur['code_zone'],
                     "nom": zone_info['nom_zone'],
                     "occupation": zone_info['occupation_actuelle'],
                     "capacite": zone_info['capacite']},
            "duree_minutes": duree, "alerts": len(alerts_to_create)
        }

    except HTTPException:
        raise
    except Exception as e:
        print(f"RFID error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ═══ DÉTECTIONS ═══
@app.get("/detections")
async def get_detections(limit: int = 1):
    try:
        conn = db.get_connection()
        cursor = conn.cursor(dictionary=True, buffered=True)
        cursor.execute("""
            SELECT d.id, d.tag_detecte as code_tag, d.date_detection,
                   v.plaque, l.code_lecteur
            FROM detections d
            LEFT JOIN vehicules v ON d.vehicule_id = v.id
            LEFT JOIN lecteurs_rfid l ON d.lecteur_id = l.id
            ORDER BY d.date_detection DESC LIMIT %s
        """, (limit,))
        result = cursor.fetchall()
        conn.close()
        return result or []
    except Exception as e:
        return []

# ═══ ALERTES ═══
@app.get("/alerts")
async def list_alerts(): return db.get_active_alerts()

@app.post("/alerts/resolve")
async def resolve_alert_body(data: AlertResolveRequest):
    if db.resolve_alert(data.alert_id):
        return {"status": "success"}
    raise HTTPException(status_code=404, detail="Alert not found")

@app.post("/alerts/{alert_id}/resolve")
async def resolve_alert(alert_id: int):
    if db.resolve_alert(alert_id):
        return {"status": "success"}
    raise HTTPException(status_code=404, detail="Alert not found")

@app.delete("/alerts")
async def clear_alerts():
    db.clear_all_alerts()
    return {"status": "success"}

# ═══ MOUVEMENTS ═══
@app.get("/movements/recent")
async def get_recent_movements(limit: int = 50):
    return db.get_recent_movements(limit)

# ═══ LECTEURS ═══
@app.get("/readers")
async def list_readers(): return db.get_all_readers()

# ═══ RÉSEAU MQTT ═══
@app.get("/network/stafim")
async def get_stafim_network():
    try: return db.get_stafim_network()
    except: return []

@app.get("/network/available")
async def get_available_stafim():
    try: return db.get_available_stafim(exclude_id=STAFIM_CONFIG['stafim_id'])
    except: return []

@app.get("/network/status")
async def get_network_status():
    return {"stafim_id": STAFIM_CONFIG['stafim_id'],
            "nom": STAFIM_CONFIG['nom'],
            "mqtt_broker": MQTT_CONFIG['broker'],
            "mqtt_connected": mqtt_connected,
            "mqtt_available": MQTT_AVAILABLE}

@app.post("/network/publish")
async def force_publish():
    threading.Thread(target=publish_my_status_sync, daemon=True).start()
    return {"status": "publishing", "topic": MQTT_CONFIG['topic_status']}

# ═══ STATISTIQUES ═══
@app.get("/stats")
async def get_stats():
    try:
        conn = db.get_connection()
        cursor = conn.cursor(dictionary=True, buffered=True)
        cursor.execute("SELECT COUNT(*) as count FROM vehicules WHERE created_at >= DATE_SUB(NOW(), INTERVAL 7 DAY)")
        vehicules_traites = cursor.fetchone()['count'] or 0
        cursor.execute("SELECT AVG(duree_minutes) as avg_time FROM mouvements WHERE duree_minutes > 0")
        temps_moyen = round(float((cursor.fetchone()['avg_time'] or 0)), 1)
        cursor.execute("SELECT COUNT(*) as count FROM alertes WHERE MONTH(created_at)=MONTH(NOW()) AND YEAR(created_at)=YEAR(NOW())")
        alertes_total = cursor.fetchone()['count'] or 0
        cursor.execute("SELECT COUNT(*) as count FROM vehicules WHERE zone_actuelle IS NOT NULL AND statut='en_zone' AND TIMESTAMPDIFF(MINUTE, created_at, NOW()) > 30")
        vehicules_bloques = cursor.fetchone()['count'] or 0
        cursor.execute("SELECT COUNT(*) as count FROM tags_rfid WHERE statut = 'libre'")
        tags_libres = cursor.fetchone()['count'] or 0
        cursor.execute("SELECT occupation_actuelle FROM zones ORDER BY id LIMIT 3")
        occupation = [z['occupation_actuelle'] for z in cursor.fetchall()] or [0,0,0]
        daily_data = []
        for i in range(6,-1,-1):
            cursor.execute("SELECT COUNT(*) as count FROM mouvements WHERE DATE(date_entree)=DATE_SUB(CURDATE(),INTERVAL %s DAY)", (i,))
            daily_data.append(cursor.fetchone()['count'] or 0)
        hourly_data = []
        for h in range(7,19):
            cursor.execute("SELECT COUNT(*) as count FROM mouvements WHERE HOUR(date_entree)=%s AND date_entree>=DATE_SUB(NOW(),INTERVAL 7 DAY)", (h,))
            hourly_data.append(cursor.fetchone()['count'] or 0)
        cursor.execute("SELECT m.zone_arrivee, ROUND(AVG(m.duree_minutes)) as avg_min FROM mouvements m WHERE m.duree_minutes>0 AND m.zone_arrivee IN (1,2,3) GROUP BY m.zone_arrivee ORDER BY m.zone_arrivee")
        zone_map = {r['zone_arrivee']: int(r['avg_min'] or 0) for r in cursor.fetchall()}
        conn.close()
        return {"vehicules_traites": vehicules_traites, "temps_moyen": temps_moyen,
                "alertes_total": alertes_total, "vehicules_bloques": vehicules_bloques,
                "daily_data": daily_data, "hourly_data": hourly_data,
                "zone_times": [zone_map.get(1,0), zone_map.get(2,0), zone_map.get(3,0)],
                "occupation": occupation, "tags_libres": tags_libres}
    except Exception as e:
        print(f"Stats error: {e}")
        return {"vehicules_traites":0,"temps_moyen":0,"alertes_total":0,"vehicules_bloques":0,
                "daily_data":[0]*7,"hourly_data":[0]*12,"zone_times":[0,0,0],"occupation":[0,0,0],"tags_libres":0}

# ═══ IA — Groq LLaMA 3.3 70B ═══
@app.post("/ai/analyze")
async def ai_analyze(req: AIRequest):
    try:
        from groq import Groq
        client = Groq(api_key=GROQ_API_KEY)
        conn = db.get_connection()
        cursor = conn.cursor(dictionary=True, buffered=True)
        cursor.execute("SELECT * FROM zones")
        zones = cursor.fetchall()
        cursor.execute("SELECT COUNT(*) as total FROM vehicules WHERE statut='en_zone'")
        vc = cursor.fetchone()['total']
        cursor.execute("SELECT COUNT(*) as total FROM alertes WHERE statut='active'")
        ac = cursor.fetchone()['total']
        cursor.execute("""SELECT v.plaque, z.code_zone, TIMESTAMPDIFF(MINUTE, v.created_at, NOW()) as minutes_en_zone
            FROM vehicules v JOIN zones z ON v.zone_actuelle=z.id
            WHERE v.statut='en_zone' AND v.zone_actuelle=1
            AND TIMESTAMPDIFF(MINUTE, v.created_at, NOW())>30""")
        bloques = cursor.fetchall()
        cursor.execute("""SELECT HOUR(date_entree) as heure, COUNT(*) as nombre_passages
            FROM mouvements WHERE date_entree>=DATE_SUB(NOW(),INTERVAL 30 DAY)
            GROUP BY HOUR(date_entree) ORDER BY nombre_passages DESC LIMIT 5""")
        peak = cursor.fetchall()
        conn.close()
        context = (f"DONNÉES STAFIM ({STAFIM_CONFIG['nom']}): "
                   f"Véhicules en zone:{vc}, Alertes:{ac}, Bloqués Z1>30min:{len(bloques)}, "
                   f"Zones:{json.dumps([dict(z) for z in zones],default=str)}, "
                   f"Heures pointe:{json.dumps([dict(h) for h in peak],default=str)}")
        if req.mode == "dashboard":
            prompt = f"{context}\nRéponds UNIQUEMENT en JSON: {{\"score\":75,\"status\":\"Système stable\",\"prediction\":\"2h\",\"zones\":[{{\"code\":\"Z1\",\"action\":\"action\",\"risk\":\"faible\"}},{{\"code\":\"Z2\",\"action\":\"action\",\"risk\":\"faible\"}},{{\"code\":\"Z3\",\"action\":\"action\",\"risk\":\"faible\"}}],\"vehicules_bloques\":[],\"heures_pointe\":[{{\"heure\":9,\"nombre_passages\":10}}],\"recommendations\":[\"rec1\",\"rec2\",\"rec3\"]}}"
        elif req.mode == "prediction":
            pct = round((req.occupation/req.capacite*100) if req.capacite else 0)
            prompt = f"{context}\nZone:{req.zone_name},{req.occupation}/{req.capacite}({pct}%)\nJSON: {{\"minutes_avant_saturation\":null,\"niveau_risque\":\"faible\",\"action\":\"action\",\"base_prediction\":\"analyse\"}}"
        else:
            prompt = f"{context}\nJSON: {{\"score_journee\":75,\"resume\":\"résumé\",\"tendance\":\"Stable\",\"positifs\":[\"p1\",\"p2\"],\"ameliorations\":[\"a1\",\"a2\"],\"conseil_demain\":\"conseil\",\"recommandations_demain\":[\"r1\",\"r2\"]}}"
        resp = client.chat.completions.create(model="llama-3.3-70b-versatile",
            messages=[{"role":"user","content":prompt}], temperature=0.3, max_tokens=800)
        raw = resp.choices[0].message.content.strip()
        if "```json" in raw: raw = raw.split("```json")[1].split("```")[0].strip()
        elif "```" in raw: raw = raw.split("```")[1].split("```")[0].strip()
        return {"status":"success","analysis":json.loads(raw)}
    except Exception as e:
        print(f"AI error: {e}")
        return _ai_fallback(req)

def _ai_fallback(req):
    if req.mode == "dashboard":
        return {"status":"success","analysis":{"score":72,"status":"Système fonctionnel",
            "prediction":"Affluence modérée dans 2h",
            "zones":[{"code":"Z1","action":"Surveiller > 30 min","risk":"moyen"},
                     {"code":"Z2","action":"Flux OK","risk":"faible"},
                     {"code":"Z3","action":"Disponible","risk":"faible"}],
            "vehicules_bloques":[],"heures_pointe":[{"heure":9,"nombre_passages":12}],
            "recommendations":["Vérifier Z1 > 30 min","Maintenir flux Z1→Z2","Optimiser tags RFID"]}}
    elif req.mode == "prediction":
        pct = round((req.occupation/req.capacite*100) if req.capacite else 0)
        risk = "critique" if pct>=90 else "eleve" if pct>=75 else "moyen" if pct>=50 else "faible"
        return {"status":"success","analysis":{"minutes_avant_saturation": max(0,int((req.capacite-req.occupation)*15)) if pct<100 else None,
            "niveau_risque":risk,"action":"Rediriger vers Z3" if risk in["critique","eleve"] else "Maintenir flux",
            "base_prediction":f"Taux {pct}%. Basé sur 30 jours."}}
    return {"status":"success","analysis":{"score_journee":75,"resume":"Journée correcte",
        "tendance":"Stable","positifs":["Flux bien géré","Alertes traitées"],
        "ameliorations":["Réduire attente Z1","Optimiser réception"],
        "conseil_demain":"Anticiper affluence 8h-10h",
        "recommandations_demain":["Pré-assigner tags","Vérifier Z2"]}}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)