# -*- coding: utf-8 -*-
"""
PocketSIGB - Système Intégré de Gestion de Bibliothèque
Conçu pour tourner en local avec Flask + SQLite (Termux friendly).
"""

import os
from datetime import datetime, date, timedelta

from flask import Flask, render_template, request, redirect, url_for, flash, abort
from flask_sqlalchemy import SQLAlchemy

basedir = os.path.abspath(os.path.dirname(__file__))

app = Flask(__name__)
app.config['SECRET_KEY'] = 'change-moi-en-production'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'pocketsigb.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# ---------------------------------------------------------------------------
# MODELES
# ---------------------------------------------------------------------------

class Usager(db.Model):
    __tablename__ = 'usagers'

    id = db.Column(db.Integer, primary_key=True)
    numero_interne = db.Column(db.String(50), unique=True, nullable=False)

    type_usager = db.Column(db.String(20), nullable=False, default='particulier')
    # 'particulier' | 'entreprise' | 'staff'

    # Champs particulier
    nom = db.Column(db.String(100))
    prenom = db.Column(db.String(100))
    age = db.Column(db.Integer)

    # Champs entreprise
    raison_sociale = db.Column(db.String(200))
    contact_referent = db.Column(db.String(150))

    # Communs
    adresse = db.Column(db.String(250))
    email = db.Column(db.String(150))
    telephone = db.Column(db.String(30))

    # Permissions / quotas
    limite_emprunts = db.Column(db.Integer, default=10)

    # Retards
    nb_retards = db.Column(db.Integer, default=0)

    # Statut
    blackliste = db.Column(db.Boolean, default=False)
    motif_blacklist = db.Column(db.Text)

    date_creation = db.Column(db.DateTime, default=datetime.utcnow)

    emprunts = db.relationship('Emprunt', backref='usager', lazy=True)

    @property
    def nom_affichage(self):
        if self.type_usager == 'entreprise':
            return self.raison_sociale or '(entreprise sans nom)'
        return f"{self.prenom or ''} {self.nom or ''}".strip() or '(sans nom)'

    @property
    def emprunts_en_cours(self):
        return [e for e in self.emprunts if e.statut == 'en_cours']

    @property
    def nb_emprunts_en_cours(self):
        return len(self.emprunts_en_cours)

    @property
    def quota_restant(self):
        return self.limite_emprunts - self.nb_emprunts_en_cours

    @property
    def emprunts_en_retard(self):
        return [e for e in self.emprunts_en_cours if e.est_en_retard]

    @property
    def est_en_retard(self):
        return len(self.emprunts_en_retard) > 0


class Document(db.Model):
    __tablename__ = 'documents'

    id = db.Column(db.Integer, primary_key=True)
    titre = db.Column(db.String(250), nullable=False)
    auteur = db.Column(db.String(200), nullable=False)
    isbn = db.Column(db.String(30))

    # Statuts possibles :
    # 'disponible'      -> à la bibliothèque, empruntable
    # 'indisponible'     -> indisponible avec justification (perdu, en réparation...)
    # 'en_magasin'        -> en magasin, réservé sur place
    # 'reserve'          -> réservé par un usager (en attente de retrait)
    # 'emprunte'         -> actuellement emprunté
    # 'consultation_sur_place' -> disponible mais non empruntable (lecture sur site)
    statut = db.Column(db.String(30), nullable=False, default='disponible')
    justification_statut = db.Column(db.Text)

    supprime = db.Column(db.Boolean, default=False)
    motif_suppression = db.Column(db.Text)

    date_ajout = db.Column(db.DateTime, default=datetime.utcnow)

    emprunts = db.relationship('Emprunt', backref='document', lazy=True)

    @property
    def emprunt_en_cours(self):
        for e in self.emprunts:
            if e.statut == 'en_cours':
                return e
        return None

    @property
    def reservation_en_cours(self):
        for e in self.emprunts:
            if e.statut == 'reservation':
                return e
        return None


class Emprunt(db.Model):
    """
    Sert à la fois pour les emprunts effectifs et les réservations.
    statut : 'en_cours' | 'rendu' | 'reservation' | 'reservation_annulee'
    """
    __tablename__ = 'emprunts'

    id = db.Column(db.Integer, primary_key=True)
    usager_id = db.Column(db.Integer, db.ForeignKey('usagers.id'), nullable=False)
    document_id = db.Column(db.Integer, db.ForeignKey('documents.id'), nullable=False)

    statut = db.Column(db.String(30), nullable=False, default='en_cours')

    date_emprunt = db.Column(db.DateTime, default=datetime.utcnow)
    date_retour_prevue = db.Column(db.Date)
    date_retour_effective = db.Column(db.DateTime)

    @property
    def est_en_retard(self):
        if self.statut != 'en_cours' or not self.date_retour_prevue:
            return False
        return date.today() > self.date_retour_prevue

    @property
    def jours_de_retard(self):
        if not self.est_en_retard:
            return 0
        return (date.today() - self.date_retour_prevue).days


STATUTS_DOCUMENT = {
    'disponible': 'Disponible (à la bibliothèque)',
    'indisponible': 'Indisponible (justifié)',
    'en_magasin': 'En magasin (réservé sur place)',
    'reserve': 'Réservé',
    'emprunte': 'Emprunté',
    'consultation_sur_place': 'Disponible - lecture sur place uniquement',
}

TYPES_USAGER = {
    'particulier': 'Particulier',
    'entreprise': 'Entreprise',
    'staff': 'Staff',
}

LIMITES_DEFAUT = {
    'particulier': 10,
    'entreprise': 25,
    'staff': 50,
}

DUREE_PRET_JOURS = {
    'particulier': 21,
    'entreprise': 30,
    'staff': 45,
}


# ---------------------------------------------------------------------------
# UTILITAIRES
# ---------------------------------------------------------------------------

def generer_numero_interne():
    """Génère un numéro interne séquentiel simple type U000001."""
    dernier = Usager.query.order_by(Usager.id.desc()).first()
    n = (dernier.id + 1) if dernier else 1
    return f"U{n:06d}"


# ---------------------------------------------------------------------------
# ROUTES - ACCUEIL
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    nb_usagers = Usager.query.count()
    nb_documents = Document.query.filter_by(supprime=False).count()
    nb_emprunts_cours = Emprunt.query.filter_by(statut='en_cours').count()
    nb_reservations = Emprunt.query.filter_by(statut='reservation').count()
    nb_blacklist = Usager.query.filter_by(blackliste=True).count()
    nb_retards = Emprunt.query.filter(
        Emprunt.statut == 'en_cours',
        Emprunt.date_retour_prevue < date.today()
    ).count()
    return render_template('index.html',
                            nb_usagers=nb_usagers,
                            nb_documents=nb_documents,
                            nb_emprunts_cours=nb_emprunts_cours,
                            nb_reservations=nb_reservations,
                            nb_blacklist=nb_blacklist,
                            nb_retards=nb_retards)


# ---------------------------------------------------------------------------
# ROUTES - USAGERS
# ---------------------------------------------------------------------------

@app.route('/usagers')
def liste_usagers():
    q = request.args.get('q', '').strip()
    type_filtre = request.args.get('type', '')

    query = Usager.query
    if type_filtre in TYPES_USAGER:
        query = query.filter_by(type_usager=type_filtre)
    if q:
        like = f"%{q}%"
        query = query.filter(
            db.or_(
                Usager.nom.ilike(like),
                Usager.prenom.ilike(like),
                Usager.raison_sociale.ilike(like),
                Usager.numero_interne.ilike(like),
                Usager.email.ilike(like),
            )
        )
    usagers = query.order_by(Usager.date_creation.desc()).all()
    return render_template('usagers_liste.html', usagers=usagers,
                            types=TYPES_USAGER, q=q, type_filtre=type_filtre)


@app.route('/usagers/nouveau/<type_usager>', methods=['GET', 'POST'])
def creer_usager(type_usager):
    if type_usager not in TYPES_USAGER:
        abort(404)

    if request.method == 'POST':
        numero_interne = request.form.get('numero_interne', '').strip() or generer_numero_interne()

        if Usager.query.filter_by(numero_interne=numero_interne).first():
            flash("Ce numéro d'identification interne existe déjà.", 'danger')
            return render_template('usager_form.html', type_usager=type_usager,
                                    types=TYPES_USAGER, form=request.form)

        usager = Usager(
            numero_interne=numero_interne,
            type_usager=type_usager,
            adresse=request.form.get('adresse', '').strip(),
            email=request.form.get('email', '').strip(),
            telephone=request.form.get('telephone', '').strip(),
        )

        if type_usager == 'entreprise':
            usager.raison_sociale = request.form.get('raison_sociale', '').strip()
            usager.contact_referent = request.form.get('contact_referent', '').strip()
        else:
            usager.nom = request.form.get('nom', '').strip()
            usager.prenom = request.form.get('prenom', '').strip()
            age = request.form.get('age', '').strip()
            usager.age = int(age) if age.isdigit() else None

        if type_usager == 'staff':
            limite = request.form.get('limite_emprunts', '').strip()
            usager.limite_emprunts = int(limite) if limite.isdigit() else LIMITES_DEFAUT['staff']
        else:
            usager.limite_emprunts = LIMITES_DEFAUT[type_usager]

        db.session.add(usager)
        db.session.commit()
        flash(f"Usager {usager.nom_affichage} créé avec succès (n° {usager.numero_interne}).", 'success')
        return redirect(url_for('fiche_usager', usager_id=usager.id))

    return render_template('usager_form.html', type_usager=type_usager,
                            types=TYPES_USAGER, form={})



@app.route('/usagers/<int:usager_id>/modifier', methods=['GET', 'POST'])
def modifier_usager(usager_id):
    usager = Usager.query.get_or_404(usager_id)

    if request.method == 'POST':
        if usager.type_usager == 'entreprise':
            usager.raison_sociale = request.form.get('raison_sociale', '').strip()
            usager.contact_referent = request.form.get('contact_referent', '').strip()
        else:
            usager.nom = request.form.get('nom', '').strip()
            usager.prenom = request.form.get('prenom', '').strip()
            age = request.form.get('age', '').strip()
            usager.age = int(age) if age.isdigit() else None

        usager.adresse = request.form.get('adresse', '').strip()
        usager.email = request.form.get('email', '').strip()
        usager.telephone = request.form.get('telephone', '').strip()

        # Numéro interne : modifiable seulement si pas déjà pris par un autre
        nouveau_num = request.form.get('numero_interne', '').strip()
        if nouveau_num and nouveau_num != usager.numero_interne:
            conflit = Usager.query.filter_by(numero_interne=nouveau_num).first()
            if conflit:
                flash("Ce numéro d'identification interne est déjà utilisé.", 'danger')
                return render_template('usager_edit.html', usager=usager, types=TYPES_USAGER)
            usager.numero_interne = nouveau_num

        db.session.commit()
        flash(f"Informations de {usager.nom_affichage} mises à jour.", 'success')
        return redirect(url_for('fiche_usager', usager_id=usager.id))

    return render_template('usager_edit.html', usager=usager, types=TYPES_USAGER)

@app.route('/usagers/<int:usager_id>')
def fiche_usager(usager_id):
    usager = Usager.query.get_or_404(usager_id)
    historique = Emprunt.query.filter_by(usager_id=usager.id).order_by(Emprunt.date_emprunt.desc()).all()
    documents_dispo = Document.query.filter_by(statut='disponible', supprime=False).order_by(Document.titre).all()
    return render_template('usager_fiche.html', usager=usager, historique=historique,
                            documents_dispo=documents_dispo)


@app.route('/usagers/<int:usager_id>/permissions', methods=['POST'])
def modifier_permissions(usager_id):
    usager = Usager.query.get_or_404(usager_id)
    limite = request.form.get('limite_emprunts', '').strip()
    if limite.isdigit() and int(limite) >= 0:
        usager.limite_emprunts = int(limite)
        db.session.commit()
        flash(f"Limite d'emprunts mise à jour : {usager.limite_emprunts} documents simultanés.", 'success')
    else:
        flash("Valeur de limite invalide.", 'danger')
    return redirect(url_for('fiche_usager', usager_id=usager.id))


@app.route('/usagers/<int:usager_id>/blacklist', methods=['POST'])
def blacklister_usager(usager_id):
    usager = Usager.query.get_or_404(usager_id)
    motif = request.form.get('motif', '').strip()
    if not motif:
        flash("Un motif est obligatoire pour blacklister un usager.", 'danger')
        return redirect(url_for('fiche_usager', usager_id=usager.id))
    usager.blackliste = True
    usager.motif_blacklist = motif
    db.session.commit()
    flash(f"Usager {usager.nom_affichage} blacklisté.", 'warning')
    return redirect(url_for('fiche_usager', usager_id=usager.id))


@app.route('/usagers/<int:usager_id>/reactiver', methods=['POST'])
def reactiver_usager(usager_id):
    usager = Usager.query.get_or_404(usager_id)
    usager.blackliste = False
    usager.motif_blacklist = None
    db.session.commit()
    flash(f"Usager {usager.nom_affichage} réactivé.", 'success')
    return redirect(url_for('fiche_usager', usager_id=usager.id))


@app.route('/usagers/<int:usager_id>/emprunter', methods=['POST'])
def emprunter_document(usager_id):
    usager = Usager.query.get_or_404(usager_id)
    document_id = request.form.get('document_id')
    document = Document.query.get_or_404(document_id)

    if usager.blackliste:
        flash("Usager blacklisté : emprunt impossible.", 'danger')
        return redirect(url_for('fiche_usager', usager_id=usager.id))

    if usager.est_en_retard:
        flash("Usager en retard sur au moins un document : nouvel emprunt bloqué tant qu'il n'a pas rendu.", 'danger')
        return redirect(url_for('fiche_usager', usager_id=usager.id))

    if usager.quota_restant <= 0:
        flash(f"Quota d'emprunts atteint ({usager.limite_emprunts} documents simultanés max).", 'danger')
        return redirect(url_for('fiche_usager', usager_id=usager.id))

    if document.statut != 'disponible':
        flash("Ce document n'est pas disponible à l'emprunt.", 'danger')
        return redirect(url_for('fiche_usager', usager_id=usager.id))

    duree = DUREE_PRET_JOURS.get(usager.type_usager, 21)
    date_retour_prevue = date.today() + timedelta(days=duree)

    emprunt = Emprunt(usager_id=usager.id, document_id=document.id, statut='en_cours',
                       date_retour_prevue=date_retour_prevue)
    document.statut = 'emprunte'
    db.session.add(emprunt)
    db.session.commit()
    flash(f"Document « {document.titre} » emprunté par {usager.nom_affichage}. "
          f"À rendre avant le {date_retour_prevue.strftime('%d/%m/%Y')}.", 'success')
    return redirect(url_for('fiche_usager', usager_id=usager.id))


@app.route('/emprunts/<int:emprunt_id>/rendre', methods=['POST'])
def rendre_document(emprunt_id):
    emprunt = Emprunt.query.get_or_404(emprunt_id)
    if emprunt.statut != 'en_cours':
        flash("Cet emprunt n'est pas en cours.", 'danger')
        return redirect(url_for('fiche_usager', usager_id=emprunt.usager_id))

    etait_en_retard = emprunt.est_en_retard
    jours = emprunt.jours_de_retard

    emprunt.statut = 'rendu'
    emprunt.date_retour_effective = datetime.utcnow()
    emprunt.document.statut = 'disponible'

    if etait_en_retard:
        emprunt.usager.nb_retards = (emprunt.usager.nb_retards or 0) + 1

    db.session.commit()

    if etait_en_retard:
        flash(f"Document « {emprunt.document.titre} » rendu avec {jours} jour(s) de retard. "
              f"Total retards usager : {emprunt.usager.nb_retards}.", 'warning')
    else:
        flash(f"Document « {emprunt.document.titre} » rendu dans les délais.", 'success')
    return redirect(url_for('fiche_usager', usager_id=emprunt.usager_id))


# ---------------------------------------------------------------------------
# ROUTES - DOCUMENTS
# ---------------------------------------------------------------------------

@app.route('/documents')
def liste_documents():
    q = request.args.get('q', '').strip()
    statut_filtre = request.args.get('statut', '')

    query = Document.query.filter_by(supprime=False)
    if statut_filtre in STATUTS_DOCUMENT:
        query = query.filter_by(statut=statut_filtre)
    if q:
        like = f"%{q}%"
        query = query.filter(
            db.or_(
                Document.titre.ilike(like),
                Document.auteur.ilike(like),
                Document.isbn.ilike(like),
            )
        )
    documents = query.order_by(Document.date_ajout.desc()).all()
    return render_template('documents_liste.html', documents=documents,
                            statuts=STATUTS_DOCUMENT, q=q, statut_filtre=statut_filtre)


@app.route('/documents/nouveau', methods=['GET', 'POST'])
def creer_document():
    if request.method == 'POST':
        titre = request.form.get('titre', '').strip()
        auteur = request.form.get('auteur', '').strip()
        isbn = request.form.get('isbn', '').strip() or None

        if not titre or not auteur:
            flash("Le titre et l'auteur sont obligatoires.", 'danger')
            return render_template('document_form.html', form=request.form)

        doc = Document(titre=titre, auteur=auteur, isbn=isbn, statut='disponible')
        db.session.add(doc)
        db.session.commit()
        flash(f"Document « {doc.titre} » ajouté.", 'success')
        return redirect(url_for('fiche_document', document_id=doc.id))

    return render_template('document_form.html', form={})


@app.route('/documents/<int:document_id>')
def fiche_document(document_id):
    document = Document.query.get_or_404(document_id)
    historique = Emprunt.query.filter_by(document_id=document.id).order_by(Emprunt.date_emprunt.desc()).all()
    return render_template('document_fiche.html', document=document, statuts=STATUTS_DOCUMENT,
                            historique=historique)


@app.route('/documents/<int:document_id>/statut', methods=['POST'])
def changer_statut_document(document_id):
    document = Document.query.get_or_404(document_id)
    nouveau_statut = request.form.get('statut')
    justification = request.form.get('justification', '').strip()

    if nouveau_statut not in STATUTS_DOCUMENT:
        flash("Statut invalide.", 'danger')
        return redirect(url_for('fiche_document', document_id=document.id))

    if nouveau_statut == 'indisponible' and not justification:
        flash("Une justification est obligatoire pour le statut 'indisponible'.", 'danger')
        return redirect(url_for('fiche_document', document_id=document.id))

    document.statut = nouveau_statut
    document.justification_statut = justification if nouveau_statut in ('indisponible', 'en_magasin') else None
    db.session.commit()
    flash(f"Statut du document mis à jour : {STATUTS_DOCUMENT[nouveau_statut]}.", 'success')
    return redirect(url_for('fiche_document', document_id=document.id))


@app.route('/documents/<int:document_id>/reserver', methods=['POST'])
def reserver_document(document_id):
    document = Document.query.get_or_404(document_id)
    usager_id = request.form.get('usager_id')
    usager = Usager.query.get_or_404(usager_id)

    if usager.blackliste:
        flash("Usager blacklisté : réservation impossible.", 'danger')
        return redirect(url_for('fiche_document', document_id=document.id))

    if document.statut not in ('disponible', 'en_magasin'):
        flash("Ce document ne peut pas être réservé dans son statut actuel.", 'danger')
        return redirect(url_for('fiche_document', document_id=document.id))

    reservation = Emprunt(usager_id=usager.id, document_id=document.id, statut='reservation')
    document.statut = 'reserve'
    db.session.add(reservation)
    db.session.commit()
    flash(f"Document « {document.titre} » réservé pour {usager.nom_affichage}.", 'success')
    return redirect(url_for('fiche_document', document_id=document.id))


@app.route('/documents/<int:document_id>/supprimer', methods=['POST'])
def supprimer_document(document_id):
    document = Document.query.get_or_404(document_id)
    motif = request.form.get('motif', '').strip()
    if not motif:
        flash("Un motif est obligatoire pour supprimer un document.", 'danger')
        return redirect(url_for('fiche_document', document_id=document.id))

    document.supprime = True
    document.motif_suppression = motif
    db.session.commit()
    flash(f"Document « {document.titre} » supprimé.", 'warning')
    return redirect(url_for('liste_documents'))


# ---------------------------------------------------------------------------
# LANCEMENT
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(host='0.0.0.0', port=5000, debug=True)
