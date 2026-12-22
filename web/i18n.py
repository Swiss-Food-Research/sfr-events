"""Interface texts of the hub in German, French and English.

Home, Services, Team, Membership and Imprint exist in all three languages under /de/, /fr/ and /en/.
Events, Knowledge, Pulse, Privacy and Statistics stay English (decision of 7 December 2026).
Content that staff edit lives in config/*.json; this file holds the fixed interface texts.
"""
from __future__ import annotations

LANGS = ("de", "fr", "en")
DEFAULT_LANG = "de"            # browser language neither German, French nor English
LANG_NAMES = {"de": "Deutsch", "fr": "Français", "en": "English"}
HTML_LANG = {"de": "de-CH", "fr": "fr-CH", "en": "en"}

UI: dict[str, dict[str, str]] = {
    # header and navigation
    "tab_services": {"de": "Services", "fr": "Services", "en": "Services"},
    "tab_events": {"de": "Events", "fr": "Événements", "en": "Events"},
    "tab_knowledge": {"de": "Knowledge", "fr": "Knowledge", "en": "Knowledge"},
    "tab_pulse": {"de": "Pulse", "fr": "Pulse", "en": "Pulse"},
    "tab_team": {"de": "Team", "fr": "Équipe", "en": "Team"},
    "tab_membership": {"de": "Mitgliedschaft", "fr": "Adhésion", "en": "Membership"},
    "tab_stats": {"de": "Statistik", "fr": "Statistiques", "en": "Statistics"},
    "tab_about": {"de": "Über uns", "fr": "À propos", "en": "About"},
    "nav_about": {"de": "Über uns", "fr": "À propos", "en": "About"},
    "email": {"de": "E-Mail", "fr": "E-mail", "en": "Email"},
    "nav_sections": {"de": "Bereiche", "fr": "Rubriques", "en": "Sections"},
    "nav_language": {"de": "Sprache", "fr": "Langue", "en": "Language"},
    "logo_home": {"de": "Swiss Food Research, Startseite", "fr": "Swiss Food Research, accueil",
                  "en": "Swiss Food Research, home"},
    "sign_in": {"de": "Anmelden", "fr": "Se connecter", "en": "Sign in"},
    "only_english": {"de": "Diese Seite gibt es nur auf Englisch.", "fr": "Cette page n'existe qu'en anglais.",
                     "en": "This page is in English only."},
    "to_home": {"de": "Zur deutschen Startseite", "fr": "Vers la page d'accueil en français", "en": "To the home page"},
    # footer
    "supported_by": {"de": "Unterstützt von", "fr": "Avec le soutien de", "en": "Supported by"},
    "privacy": {"de": "Datenschutz (englisch)", "fr": "Protection des données (en anglais)", "en": "Privacy"},
    "imprint": {"de": "Impressum", "fr": "Mentions légales", "en": "Imprint"},
    # sign-in dialog
    "si_title": {"de": "Anmelden", "fr": "Se connecter", "en": "Sign in"},
    "si_lead": {"de": "Mitglieder melden sich mit ihrer Geschäftsadresse an. Teilnehmende verwenden die Adresse, "
                      "mit der sie sich angemeldet haben.",
                "fr": "Les membres se connectent avec leur adresse professionnelle. Les participants utilisent "
                      "l'adresse de leur inscription.",
                "en": "Members sign in with their work address. Participants use the address they registered with."},
    "si_ms": {"de": "Mit Microsoft anmelden", "fr": "Se connecter avec Microsoft", "en": "Sign in with Microsoft"},
    "si_or": {"de": "oder", "fr": "ou", "en": "or"},
    "si_address": {"de": "Geschäftliche E-Mail-Adresse", "fr": "Adresse e-mail professionnelle", "en": "Work email address"},
    "si_send": {"de": "Anmeldelink per E-Mail senden", "fr": "M'envoyer un lien de connexion", "en": "Email me a sign-in link"},
    "si_sent_a": {"de": "Wir haben einen Anmeldelink an", "fr": "Nous avons envoyé un lien de connexion à",
                  "en": "We have sent a sign-in link to"},
    "si_sent_b": {"de": " geschickt. Öffnen Sie ihn auf diesem Gerät oder geben Sie den Code aus der E-Mail ein. "
                        "Verwenden Sie immer die neueste E-Mail.",
                  "fr": ". Ouvrez-le sur cet appareil ou saisissez le code de l'e-mail. Utilisez toujours le "
                        "dernier e-mail reçu.",
                  "en": ". Open it on this device, or enter the code from the email. Always use the most recent email."},
    "si_code": {"de": "Code", "fr": "Code", "en": "Code"},
    "si_submit": {"de": "Anmelden", "fr": "Se connecter", "en": "Sign in"},
    "close": {"de": "Schliessen", "fr": "Fermer", "en": "Close"},
    # home page
    "hero_book": {"de": "Gratis 1:1 buchen", "fr": "Réserver un 1:1 gratuit", "en": "Book a free 1:1"},
    "hero_events": {"de": "Nächste Events ansehen", "fr": "Voir les prochains événements", "en": "See upcoming events"},
    "next_events": {"de": "Nächste Events", "fr": "Prochains événements", "en": "Next events"},
    "all_events": {"de": "Alle Events", "fr": "Tous les événements", "en": "All events"},
    "no_events": {"de": "Noch sind keine Treffen geplant. Die ganze Liste enthält auch Partner-Events.",
                  "fr": "Aucune rencontre n'est encore prévue. La liste complète comprend aussi les événements partenaires.",
                  "en": "No meetings are scheduled yet. The full list includes partner events."},
    "kind_ig": {"de": "Innovationsgruppe", "fr": "Groupe d'innovation", "en": "Innovation Group"},
    "kind_sfr": {"de": "Netzwerk-Event", "fr": "Événement du réseau", "en": "Network event"},
    "register": {"de": "Anmelden", "fr": "S'inscrire", "en": "Register"},
    "details": {"de": "Details", "fr": "Détails", "en": "Details"},
    "pulse_top": {"de": "Pulse: Top 3 der Woche", "fr": "Pulse : top 3 de la semaine", "en": "Pulse: top 3 this week"},
    "more_pulse": {"de": "Mehr in Pulse", "fr": "Plus dans Pulse", "en": "More in Pulse"},
    "ai_badge": {"de": "KI-kuratiert", "fr": "Sélection par IA", "en": "AI curated"},
    "ai_note": {"de": "Von KI ausgewählt und zusammengefasst. Jede Meldung verlinkt auf ihr Original (englisch).",
                "fr": "Sélectionné et résumé par IA. Chaque article renvoie à sa source (en anglais).",
                "en": "Selected and summarised by AI. Each story links to its original."},
    "members_only": {"de": "Nur für Mitglieder", "fr": "Réservé aux membres", "en": "Members only"},
    "radicle_text": {"de": "Themenartikel zur Schweizer Agro-Food-Forschung, mehr als 9'000 geförderte Projekte mit ihren "
                           "Forschungslücken und ein Förderfinder, der Ihre Idee dem passenden Programm zuordnet.",
                     "fr": "Des articles thématiques sur la recherche agroalimentaire suisse, plus de 9'000 projets "
                           "financés avec leurs lacunes de recherche et un outil qui associe votre idée au bon "
                           "programme de financement.",
                     "en": "Topic articles on Swiss agro-food research, more than 9'000 funded projects with their research "
                           "gaps, and a funding finder that matches your idea to the right programme."},
    "open_radicle": {"de": "Radicle öffnen", "fr": "Ouvrir Radicle", "en": "Open Radicle"},
    "become_member": {"de": "Mitglied werden", "fr": "Devenir membre", "en": "Become a member"},
    "members_sign_in": {"de": "Mitglieder: anmelden", "fr": "Membres : se connecter", "en": "Members: sign in"},
    "subscribe": {"de": "Abonnieren", "fr": "S'abonner", "en": "Subscribe"},
    # quotes of members and partners (moving band)
    "tm_pause": {"de": "Anhalten", "fr": "Mettre en pause", "en": "Pause"},
    "tm_play": {"de": "Weiterlaufen lassen", "fr": "Reprendre", "en": "Play"},
    # free 1:1 block
    "free_1on1": {"de": "Gratis 1:1-Gespräch", "fr": "Entretien 1:1 gratuit", "en": "Free 1:1 session"},
    "browse_services": {"de": "Oder alle unsere Services ansehen", "fr": "Ou parcourir tous nos services",
                        "en": "Or browse all our services"},
    "pick_time": {"de": "Wählen Sie einen passenden Termin", "fr": "Choisissez un créneau qui vous convient",
                  "en": "Pick a time that suits you"},
    "show_slots": {"de": "Freie Termine anzeigen", "fr": "Afficher les créneaux libres", "en": "Show available slots"},
    "cal_note": {"de": "Der Kalender kommt von Calendly, einem externen Buchungsdienst. Er lädt erst nach Ihrem Klick, "
                       "danach kann Calendly Cookies setzen.",
                 "fr": "Le calendrier est fourni par Calendly, un service de réservation externe. Il ne se charge "
                       "qu'après votre clic, et Calendly peut alors déposer des cookies.",
                 "en": "The calendar is provided by Calendly, a third-party booking service. It loads only after you "
                       "click, and Calendly may then set cookies."},
    "open_calendly": {"de": "In Calendly öffnen", "fr": "Ouvrir dans Calendly", "en": "Open in Calendly"},
    # services page
    "svc_mine": {"de": "Ihre Vorteile als Mitglied", "fr": "Vos avantages de membre", "en": "Your member advantages"},
    "svc_mine_lead": {"de": "Als Mitglied erhalten Sie bei diesen {n} Services bessere Konditionen.",
                      "fr": "En tant que membre, vous bénéficiez de meilleures conditions pour ces {n} services.",
                      "en": "As a member you get better terms for these {n} services."},
    "svc_need": {"de": "Was brauchen Sie?", "fr": "De quoi avez-vous besoin ?", "en": "What do you need?"},
    "svc_choose": {"de": "Wählen Sie, was Sie brauchen", "fr": "Choisissez ce dont vous avez besoin",
                   "en": "Choose what you need"},
    "cta_events": {"de": "Nächste Events ansehen", "fr": "Voir les prochains événements", "en": "See upcoming events"},
    "cta_radicle": {"de": "Radicle öffnen", "fr": "Ouvrir Radicle", "en": "Open Radicle – Knowledge"},
    "cta_ig": {"de": "Nächste IG-Treffen ansehen", "fr": "Voir les prochaines rencontres des GI",
               "en": "See upcoming IG meetings"},
    "cta_booster": {"de": "Zum Booster", "fr": "Vers le Booster", "en": "Visit the Booster"},
    "cta_maas": {"de": "MaaS anfragen", "fr": "Demander MaaS", "en": "Request MaaS"},
    "cta_book": {"de": "Gratis 1:1 buchen", "fr": "Réserver un 1:1 gratuit", "en": "Book a free 1:1"},
    "cta_talk": {"de": "Mit uns sprechen", "fr": "Nous contacter", "en": "Talk to us"},
    # team page
    "team_title": {"de": "Die Menschen hinter Swiss Food Research.",
                   "fr": "Les personnes derrière Swiss Food Research.",
                   "en": "The people behind Swiss Food Research."},
    "team_lead": {"de": "Die Geschäftsstelle führt das Netzwerk, der Vorstand trägt den Verein, und in jeder "
                        "Innovationsgruppe setzt ein Steuerboard das Programm.",
                  "fr": "Le secrétariat anime le réseau, le comité porte l'association, et dans chaque groupe "
                        "d'innovation un steering board fixe le programme.",
                  "en": "The office runs the network, the board carries the association, and in every Innovation "
                        "Group a steering board sets the programme."},
    "team_office": {"de": "Geschäftsstelle", "fr": "Secrétariat", "en": "Office"},
    "team_board": {"de": "Vorstand", "fr": "Comité", "en": "Board"},
    "team_groups": {"de": "Innovationsgruppen", "fr": "Groupes d'innovation", "en": "Innovation Groups"},
    "team_groups_lead": {"de": "Für jede Gruppe: wer sie bei Swiss Food Research betreut und wer im Steuerboard sitzt.",
                         "fr": "Pour chaque groupe : qui le suit chez Swiss Food Research et qui siège au steering board.",
                         "en": "For each group: who looks after it at Swiss Food Research and who sits on its steering board."},
    "team_ig_lead": {"de": "Betreut von", "fr": "Suivi par", "en": "Looked after by"},
    "team_steering": {"de": "Steuerboard", "fr": "Steering board", "en": "Steering board"},
    "team_bio_open": {"de": "Profil von {name} öffnen", "fr": "Ouvrir le profil de {name}", "en": "Open the profile of {name}"},
    "team_president": {"de": "Präsident", "fr": "Président", "en": "President"},
    "team_contact": {"de": "Allgemeiner Kontakt", "fr": "Contact général", "en": "General contact"},
    # membership page
    "mem_eyebrow": {"de": "Mitgliedschaft", "fr": "Adhésion", "en": "Membership"},
    "mem_benefits": {"de": "Vorteile", "fr": "Avantages", "en": "Benefits"},
    "mem_fees": {"de": "Mitgliederbeiträge", "fr": "Cotisations", "en": "Membership fees"},
    "mem_per_year": {"de": "pro Jahr", "fr": "par an", "en": "per year"},
    "mem_how": {"de": "So werden Sie Mitglied", "fr": "Comment devenir membre", "en": "How to join"},
    "mem_step1": {"de": "Antrag herunterladen und ausfüllen", "fr": "Télécharger et remplir la demande",
                  "en": "Download and complete the application"},
    "mem_step2": {"de": "Kontaktformular ausfüllen und den Antrag anhängen", "fr": "Remplir le formulaire de "
                  "contact et joindre la demande", "en": "Fill in the contact form and attach the application"},
    "mem_step3": {"de": "Nach Prüfung Ihrer Angaben melden wir uns bei Ihnen.",
                  "fr": "Après vérification de vos données, nous prenons contact avec vous.",
                  "en": "Once we have checked your details, we get in touch."},
    "mem_form_enterprise": {"de": "Antrag für Firmen, Start-ups, Verbände, Vereine, Landwirtschaftsbetriebe und Einzelpersonen",
                            "fr": "Demande pour entreprises, start-up, associations, exploitations agricoles et personnes physiques",
                            "en": "Application for companies, start-ups, associations, farms and individuals"},
    "mem_form_institutes": {"de": "Antrag für Forschungsinstitutionen", "fr": "Demande pour institutions de recherche",
                            "en": "Application for research institutions"},
    "mem_form_note": {"de": "PDF, englisch", "fr": "PDF, en anglais", "en": "PDF"},
    "mem_contact_form": {"de": "Kontaktformular", "fr": "Formulaire de contact", "en": "Contact form"},
    "mem_show_form": {"de": "Formular anzeigen", "fr": "Afficher le formulaire", "en": "Show the form"},
    "mem_form_third": {"de": "Das Formular kommt von monday.com und lädt erst nach Ihrem Klick.",
                       "fr": "Le formulaire est fourni par monday.com et ne se charge qu'après votre clic.",
                       "en": "The form is provided by monday.com and loads only after you click."},
    "mem_open_form": {"de": "In neuem Fenster öffnen", "fr": "Ouvrir dans une nouvelle fenêtre",
                      "en": "Open in a new window"},
    "mem_questions": {"de": "Noch Fragen zur Mitgliedschaft?", "fr": "Des questions sur l'adhésion ?",
                      "en": "Questions about membership?"},
    "mem_questions_text": {"de": "Wir zeigen Ihnen gerne, welche Services und Events Ihnen eine Mitgliedschaft "
                                 "bringt. Buchen Sie ein Gespräch oder schreiben Sie uns.",
                           "fr": "Nous vous montrons volontiers quels services et événements l'adhésion vous "
                                 "apporte. Réservez un entretien ou écrivez-nous.",
                           "en": "We are happy to show you which services and events membership brings you. "
                                 "Book a talk or write to us."},
    "mem_voices": {"de": "Stimmen aus dem Netzwerk", "fr": "Voix du réseau", "en": "Voices from the network"},
    # imprint
    "imp_title": {"de": "Impressum", "fr": "Mentions légales", "en": "Imprint"},
    # association page (About > Association)
    "tab_association": {"de": "Verein", "fr": "Association", "en": "Association"},
    "as_jump": {"de": "Auf dieser Seite", "fr": "Sur cette page", "en": "On this page"},
    "as_association": {"de": "Der Verein", "fr": "L'association", "en": "The association"},
    "as_values": {"de": "Unsere Werte", "fr": "Nos valeurs", "en": "Our values"},
    "as_purpose": {"de": "Zweck", "fr": "But", "en": "Purpose"},
    "as_organs": {"de": "So sind wir organisiert", "fr": "Notre organisation", "en": "How we are organised"},
    "as_funding": {"de": "Finanzierung", "fr": "Financement", "en": "Funding"},
    "as_charter": {"de": "Charta", "fr": "Charte", "en": "Charter"},
    "as_charter_title": {"de": "Unsere Charta: One Planetary Health", "fr": "Notre charte: One Planetary Health",
                         "en": "Our charter: One Planetary Health"},
    "as_principle": {"de": "Leitsatz", "fr": "Principe directeur", "en": "Guiding principle"},
    "as_principles": {"de": "Unsere Grundsätze", "fr": "Nos principes", "en": "Our principles"},
    "as_fields": {"de": "Unsere Handlungsfelder", "fr": "Nos domaines d'action", "en": "Our fields of action"},
    "as_commitments": {"de": "Wir engagieren uns ausserdem für", "fr": "Nous nous engageons aussi pour",
                       "en": "We are also committed to"},
    "as_charter_pdf": {"de": "Charta als PDF", "fr": "Charte en PDF", "en": "Charter as PDF"},
    "as_assembly": {"de": "Vereinsversammlung", "fr": "Assemblée des membres", "en": "Members' assembly"},
    "as_past": {"de": "Frühere Versammlungen", "fr": "Assemblées précédentes", "en": "Past assemblies"},
    "as_agenda": {"de": "Traktanden", "fr": "Ordre du jour", "en": "Agenda"},
    "as_older": {"de": "Ältere anzeigen ({a} bis {b})", "fr": "Afficher les plus anciens ({a} à {b})",
                 "en": "Show older ({a} to {b})"},
    "as_event": {"de": "Zum Event", "fr": "Voir l'événement", "en": "Event page"},
    "as_members_only": {"de": "Für Mitglieder: Bitte melden Sie sich mit Ihrer Arbeits-E-Mail an.",
                        "fr": "Réservé aux membres: connectez-vous avec votre e-mail professionnel.",
                        "en": "For members: sign in with your work email."},
    "as_documents": {"de": "Dokumente", "fr": "Documents", "en": "Documents"},
    "as_media": {"de": "Medien", "fr": "Médiathèque", "en": "Media library"},
    "as_statutes": {"de": "Statuten", "fr": "Statuts", "en": "Statutes"},
    "as_regulations": {"de": "Geschäftsreglement", "fr": "Règlement de gestion", "en": "Business regulations"},
    "as_reports": {"de": "Jahresberichte", "fr": "Rapports annuels", "en": "Annual reports"},
    "as_translation": {"de": "Die Übersetzungen dienen der Information; massgebend ist der deutsche Text.",
                       "fr": "Les traductions sont fournies à titre d'information; seul le texte allemand fait foi.",
                       "en": "Translations are for information; the German text is binding."},
    "doc_minutes": {"de": "Protokoll", "fr": "Procès-verbal", "en": "Minutes"},
    "doc_slides": {"de": "Präsentation", "fr": "Présentation", "en": "Presentation"},
    "doc_financial": {"de": "Finanzbericht", "fr": "Rapport financier", "en": "Financial report"},
    "doc_auditors": {"de": "Revisionsbericht", "fr": "Rapport de révision", "en": "Auditors' report"},
    "doc_report": {"de": "Jahresbericht", "fr": "Rapport annuel", "en": "Annual report"},
    "doc_votes": {"de": "Abstimmungsresultate", "fr": "Résultats des votes", "en": "Voting results"},
    # member list (About > Members)
    "tab_members": {"de": "Mitglieder", "fr": "Membres", "en": "Members"},
    "mbl_count": {"de": "{n} Mitglieder", "fr": "{n} membres", "en": "{n} members"},
    "mbl_lead": {"de": "Ein Netzwerk vom Acker bis auf den Teller.", "fr": "Un réseau de la fourche à la fourchette.",
                 "en": "One network from farm to fork."},
    "mbl_search": {"de": "Mitglieder suchen", "fr": "Rechercher un membre", "en": "Search members"},
    "mbl_all": {"de": "Alle", "fr": "Tous", "en": "All"},
    "mbl_ig": {"de": "Innovationsgruppe", "fr": "Groupe d'innovation", "en": "Innovation Group"},
    "mbl_sector": {"de": "Sektor", "fr": "Secteur", "en": "Sector"},
    "mbl_none": {"de": "Keine Mitglieder gefunden.", "fr": "Aucun membre trouvé.", "en": "No members found."},
    "mbl_join": {"de": "Mitglied werden", "fr": "Devenir membre", "en": "Become a member"},
}

# Texts the browser scripts need (app.js, home.js, booking.js, membership.js); shell() hands over
# the current language's set as window.SFR_T.
JS: dict[str, dict[str, str]] = {
    "error": {"de": "Etwas ist schiefgelaufen. Bitte versuchen Sie es noch einmal.",
              "fr": "Une erreur s'est produite. Veuillez réessayer.", "en": "Something went wrong. Please try again."},
    "wait": {"de": "Bitte warten Sie eine Minute, bevor Sie einen neuen Link anfordern.",
             "fr": "Veuillez attendre une minute avant de demander un nouveau lien.",
             "en": "Please wait a minute before requesting another link."},
    "badcode": {"de": "Dieser Code ist ungültig oder abgelaufen. Fordern Sie einen neuen Link an.",
                "fr": "Ce code n'est pas valable ou a expiré. Demandez un nouveau lien.",
                "en": "This code is not valid or has expired. Request a new link."},
    "opening_ms": {"de": "Microsoft-Anmeldung wird geöffnet ...", "fr": "Ouverture de la connexion Microsoft ...",
                   "en": "Opening Microsoft sign-in ..."},
    "sending": {"de": "Wird gesendet ...", "fr": "Envoi ...", "en": "Sending ..."},
    "checking": {"de": "Wird geprüft ...", "fr": "Vérification ...", "en": "Checking ..."},
    "sign_in": {"de": "Anmelden", "fr": "Se connecter", "en": "Sign in"},
    "sign_out": {"de": "Abmelden", "fr": "Se déconnecter", "en": "Sign out"},
    "role_staff": {"de": "Team", "fr": "Équipe", "en": "Staff"},
    "role_member": {"de": "Mitglied", "fr": "Membre", "en": "Member"},
    "role_participant": {"de": "Teilnehmende", "fr": "Participant", "en": "Participant"},
    "role_none": {"de": "Kein Zugang", "fr": "Pas d'accès", "en": "No access"},
    "added_today": {"de": "Heute hinzugefügt", "fr": "Ajouté aujourd'hui", "en": "Added today"},
    "added_yesterday": {"de": "Gestern hinzugefügt", "fr": "Ajouté hier", "en": "Added yesterday"},
    "added_days": {"de": "Vor {n} Tagen hinzugefügt", "fr": "Ajouté il y a {n} jours", "en": "Added {n} days ago"},
    "research_paper": {"de": "Forschungsarbeit", "fr": "Article de recherche", "en": "Research paper"},
    "book_title": {"de": "Gratis 1:1-Gespräch buchen", "fr": "Réserver un entretien 1:1 gratuit",
                   "en": "Book a free 1:1 session"},
    "form_title": {"de": "Kontaktformular Mitgliedschaft", "fr": "Formulaire de contact adhésion",
                   "en": "Membership contact form"},
    "mail_alt": {"de": "Kein E-Mail-Fenster geöffnet? Schreiben Sie hier:", "fr": "Aucune fenêtre d'e-mail ne s'est ouverte ? Écrivez ici :",
                 "en": "No email window opened? Write it here instead:"},
    "mail_outlook": {"de": "Outlook im Web", "fr": "Outlook sur le web", "en": "Outlook on the web"},
    "mail_copy": {"de": "Adresse und Text kopieren", "fr": "Copier l'adresse et le texte", "en": "Copy address and text"},
    "mail_copied": {"de": "Kopiert: ", "fr": "Copié : ", "en": "Copied: "},
    "mail_copy_this": {"de": "Zum Kopieren:", "fr": "À copier :", "en": "Copy this:"},
    "mail_to": {"de": "An", "fr": "À", "en": "To"},
    "mail_subject": {"de": "Betreff", "fr": "Objet", "en": "Subject"},
    "doc_opening": {"de": "Wird geöffnet ...", "fr": "Ouverture ...", "en": "Opening ..."},
    "doc_no_access": {"de": "Dieses Dokument ist für Mitglieder von Swiss Food Research.",
                      "fr": "Ce document est réservé aux membres de Swiss Food Research.",
                      "en": "This document is for members of Swiss Food Research."},
    "doc_unavailable": {"de": "Das Dokument ist gerade nicht verfügbar.", "fr": "Le document n'est pas disponible pour le moment.",
                        "en": "The document is not available right now."},
    "media_loading": {"de": "Dateien werden geladen ...", "fr": "Chargement des fichiers ...", "en": "Loading the files ..."},
    "media_empty": {"de": "Noch keine Dateien.", "fr": "Aucun fichier pour le moment.", "en": "No files yet."},
    "media_general": {"de": "Allgemein", "fr": "Général", "en": "General"},
    "media_no_access": {"de": "Diese Dateien sind für die Geschäftsstelle und den Vorstand von Swiss Food Research.",
                        "fr": "Ces fichiers sont réservés au secrétariat et au comité de Swiss Food Research.",
                        "en": "These files are for the office and the board of Swiss Food Research."},
    "mbl_shown": {"de": "{n} von {total} Mitgliedern", "fr": "{n} membres sur {total}", "en": "{n} of {total} members"},
}


def tr(key: str, lang: str) -> str:
    """The interface text `key` in `lang` (English when missing)."""
    entry = UI[key]
    return entry.get(lang) or entry["en"]


def loc(value, lang: str):
    """A config value in `lang`: dicts keyed by language give that language (else English, else German);
    anything else is returned as it is."""
    if isinstance(value, dict) and set(value) & set(LANGS):
        return value.get(lang) or value.get("en") or value.get("de") or ""
    if isinstance(value, list):
        return [loc(v, lang) for v in value]
    return value


def js_strings(lang: str) -> dict[str, str]:
    return {k: v.get(lang) or v["en"] for k, v in JS.items()}
