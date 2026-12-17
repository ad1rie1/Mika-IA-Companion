/**
 * Paramètres › Compte : son nom (celui sous lequel Mika la connaît), son identifiant, son rôle, ce qu'elle sait de toi
 * (« Lui demander » ouvre le chat, la question posée) ; son mot de passe (le changer ferme toutes ses sessions : on se
 * reconnecte) ; le thème de ce navigateur.
 */
import { tr } from "../../lang/tr";
import type { Me } from "../../api/me";
import { savePassword, saveName } from "../../api/settings";
import { h } from "../../shell/dom";
import { closeModal, openModal, toast } from "../../shell/float";
import { ico } from "../../shell/icons";
import { currentChoice } from "../../shell/theme";
import { askMika } from "../../shared/ask";
import { readForm, row, section, seg, showFieldErrors, showRefusal, subTabs, text, type Page } from "../../shared/settings";
import * as store from "../../shared/store";

const SUBS = [["compte", tr("Ton compte")], ["securite", tr("Mot de passe")], ["apparence", tr("Apparence")]] as const;

function roleTags(me: Me): string {
  const tags = [
    ...(me.owner ? [`<span class="tag accent">${tr`Propriétaire`}</span>`] : []),
    ...(me.operator ? [`<span class="tag">${tr`Opérateur`}</span>`] : []),
  ];
  return tags.join("") || `<span class="tag">${tr`Une personne`}</span>`;
}

function roleHelp(me: Me): string {
  if (me.operator) return tr("Un opérateur parle avec elle et ouvre aussi la console : tout ce qu'elle vit, sa configuration, les approbations et les apps.");
  if (me.owner) return tr("Une de ses propriétaires : ce qui est « à toi » est à toi.");
  return tr("Une personne qui a un compte : ce que tu branches ici est à toi seule.");
}

export const PASSWORD_HELP = tr("8 caractères au moins, pas seulement des chiffres, sans ton identifiant dedans.");
/** La question que « Lui demander » pose dans le chat. */
export const ASK_ME = tr("Qu'est-ce que tu sais de moi ?");

/** La borne de `current` et `password` dans l'API (au-delà : 400, jamais coupé). */
const PASSWORD_MAX = 200;

function passwordModal(): void {
  const el = openModal({
    title: tr("Changer le mot de passe"),
    size: "narrow",
    body: `<form class="stack" data-pw>
      <label class="field"><span>${tr`Mot de passe actuel`}</span><input type="password" name="current" autocomplete="current-password" maxlength="${PASSWORD_MAX}"></label>
      <label class="field"><span>${tr`Nouveau mot de passe`}</span><input type="password" name="password" autocomplete="new-password" maxlength="${PASSWORD_MAX}"></label>
      <label class="field"><span>${tr`Encore une fois`}</span><input type="password" name="again" autocomplete="new-password" maxlength="${PASSWORD_MAX}"></label>
      <p class="small muted">${tr`${h(PASSWORD_HELP)} Toutes tes sessions se fermeront, celle-ci comprise : tu te reconnecteras.`}</p>
      <p class="small cf-error" data-erreur hidden></p></form>`,
    foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Annuler`}</button>
      <button class="btn primary" type="button" data-ok>${ico("key", "sm")}${tr`Changer`}</button>`,
  });
  const form = el.querySelector<HTMLFormElement>("[data-pw]")!;
  const ok = el.querySelector<HTMLButtonElement>("[data-ok]")!;
  const error = el.querySelector<HTMLElement>("[data-erreur]")!;
  /** Un refus sans champ (trop d'essais : 429, le serveur muet) : dit dans la fenêtre, qui reste ouverte. */
  const say = (text: string) => {
    error.innerHTML = text ? `${ico("alert", "xs")}<span>${h(text)}</span>` : "";
    error.hidden = !text;
  };
  const submit = async () => {
    const v = readForm(form);
    const errors: Record<string, string> = {};
    if (!v.current) errors.current = tr("ton mot de passe actuel");
    if (!v.password) errors.password = tr("le nouveau");
    else if (v.password !== v.again) errors.again = tr("les deux ne sont pas les mêmes");
    say("");
    if (Object.keys(errors).length) {
      showFieldErrors(form, errors);
      return;
    }
    ok.disabled = true;
    try {
      const done = await savePassword(String(v.current), String(v.password));
      closeModal(el);
      toast(done.message || tr("Mot de passe changé : reconnecte-toi."), { ico: "key", duration: 3000 });
      // ses sessions sont fermées : la connexion, avec le nouveau
      window.setTimeout(() => location.reload(), 1600);
    } catch (err) {
      ok.disabled = false;
      showRefusal(form, err, say);
    }
  };
  ok.addEventListener("click", () => void submit());
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    void submit();
  });
}

export const accountPage: Page = {
  id: "compte",
  needs: () => [store.me],
  view(_item, host) {
    const me = store.me.value!;
    const active = host.sub("compte", "compte");
    const account = section(
      tr("Ton compte"),
      row(tr("Nom affiché"), tr("Le nom sous lequel elle te connaît."), text("name", me.name, 'autocomplete="name" maxlength="120"')) +
        row(tr("Identifiant"), tr("Celui de la connexion, sur le web comme sur le téléphone."), `<span class="mono">${h(me.username)}</span><span class="tag">${tr`ne change pas`}</span>`) +
        row(tr("Ton rôle"), roleHelp(me), roleTags(me)) +
        row(tr("Ce qu'elle sait de toi"), tr("Ce qu'elle a retenu de toi se demande à elle, dans le chat."), `<button class="btn xs ghost" type="button" data-act="ask-me" title="${h(ASK_ME)}">${ico("sparkle", "xs")}${tr`Lui demander`}</button>`),
      { sub: "compte", hidden: active !== "compte" },
    );
    const security = section(
      tr("Mot de passe"),
      row(tr("Mot de passe"), PASSWORD_HELP, `<button class="btn sm" type="button" data-act="password">${ico("key", "sm")}${tr`Changer le mot de passe`}</button>`) +
        row(tr("Tes téléphones"), tr("Chaque téléphone a sa propre clé : tu le révoques sans toucher au mot de passe."), `<a class="btn sm" href="#parametres/telephones">${ico("phone", "sm")}${tr`Tes téléphones`}</a>`),
      { sub: "securite", hidden: active !== "securite" },
    );
    const looks = `<div data-ignore>${section(
      tr("Apparence"),
      row(tr("Thème"), tr("Celui du système, ou toujours clair, ou toujours sombre. Il vaut pour ce navigateur."), seg("theme", [["system", tr("Système")], ["light", tr("Clair")], ["dark", tr("Sombre")]], currentChoice())),
      { sub: "apparence", hidden: active !== "apparence" },
    )}</div>`;
    return `<form class="set-page" data-form="compte">${subTabs("compte", SUBS, active)}${account}${security}${looks}</form>`;
  },
  act(name, _el, _item, host) {
    if (name === "password") passwordModal();
    else if (name === "ask-me") askMika(host.shell, ASK_ME);
  },
  async save(form, changes, _values, _item, host) {
    if (!("name" in changes)) return true;
    const name = String(changes.name).trim();
    try {
      const done = await saveName(name);
      toast(done.message || tr("Enregistré."), { ico: "check" });
      host.shell.setAccount({ ...host.shell.user, displayName: name });
      await host.reload(store.me);
      return true;
    } catch (err) {
      showRefusal(form, err);
      return false;
    }
  },
};
