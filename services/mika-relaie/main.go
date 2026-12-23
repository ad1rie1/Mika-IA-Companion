// Mika relaie : un programme à poser sur une machine d'un autre réseau. Il se branche de lui-même au serveur de Mika
// (en sortie, rien à ouvrir sur la box) et lui prête trois gestes depuis ce réseau : ouvrir une connexion TCP (le
// bastion y fait passer son SSH, déjà chiffré), pinger, chercher les appareils et leurs ports ouverts (ADR 0392).
//
// Il n'écoute sur aucun port, n'exécute aucune commande et ne lit aucun fichier de la machine, sauf sa configuration.
// Chaque geste qu'on lui demande s'écrit à l'écran.
package main

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"math/rand/v2"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"syscall"
	"time"
)

// version : posée à la construction (construire.sh).
var version = "dev"

// Les sorties : 0 arrêté par la personne, 1 configuration, 2 clé refusée, 3 la même clé branchée ailleurs.
const (
	exitConfig   = 1
	exitRefused  = 2
	exitReplaced = 3
)

type config struct {
	Server string `json:"serveur"`
	Key    string `json:"cle"`
	Name   string `json:"relais,omitempty"` // le nom du relais, et à qui il est : dits au lancement
	Owner  string `json:"pour,omitempty"`
}

// besideName : la configuration que le zip du serveur pose à côté du programme.
const besideName = "mika-relaie.json"

// beside rend la configuration posée à côté du programme ; vide s'il n'y en a pas.
func beside() string {
	exe, err := os.Executable()
	if err != nil {
		return ""
	}
	if real, err := filepath.EvalSymlinks(exe); err == nil {
		exe = real
	}
	path := filepath.Join(filepath.Dir(exe), besideName)
	if info, err := os.Stat(path); err != nil || !info.Mode().IsRegular() {
		return ""
	}
	return path
}

// configPath : la configuration posée à côté du programme, sinon celle du compte.
func configPath() (string, error) {
	if path := beside(); path != "" {
		return path, nil
	}
	dir, err := os.UserConfigDir()
	if err != nil {
		return "", err
	}
	return filepath.Join(dir, "mika-relaie", "config.json"), nil
}

func readConfig(path string) (config, error) {
	var c config
	raw, err := os.ReadFile(path)
	if err != nil {
		return c, err
	}
	return c, json.Unmarshal(raw, &c)
}

// writeConfig garde l'adresse et la clé, lisibles de ce compte seul.
func writeConfig(path string, c config) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	raw, err := json.MarshalIndent(c, "", "  ")
	if err != nil {
		return err
	}
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, append(raw, '\n'), 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

func ask(in *bufio.Reader, question string) string {
	fmt.Print(question)
	line, _ := in.ReadString('\n')
	return strings.TrimSpace(line)
}

// settle rend l'adresse et la clé : les arguments, sinon l'environnement, sinon la configuration gardée, sinon ce que
// la personne tape. asked : elles viennent d'elle (arguments ou saisie), donc à garder une fois acceptées.
func settle(args []string, path string) (c config, asked bool) {
	if kept, err := readConfig(path); err == nil {
		c = kept
	}
	if v := os.Getenv("MIKA_RELAIE_SERVEUR"); v != "" {
		c.Server = v
	}
	if v := os.Getenv("MIKA_RELAIE_CLE"); v != "" {
		c.Key = v
	}
	if len(args) > 0 {
		c.Server, asked = args[0], true
	}
	if len(args) > 1 {
		c.Key = args[1]
	}
	in := bufio.NewReader(os.Stdin)
	if c.Server == "" && c.Key == "" {
		fmt.Printf(say("Rien n'est réglé ici. Si ce programme vient d'un zip, décompresse tout le dossier d'abord : %s doit "+
			"rester à côté de lui.\n", "Nothing is set up here. If this program comes from a zip, extract the whole folder "+
			"first: %s must stay next to it.\n"), besideName)
	}
	if c.Server == "" {
		c.Server, asked = ask(in, say("Adresse de Mika (https://…) : ", "Mika's address (https://…): ")), true
	}
	if c.Key == "" {
		c.Key, asked = ask(in, say("Clé du relais (mkr_…) : ", "Relay key (mkr_…): ")), true
	}
	return c, asked
}

func usage() {
	fmt.Fprint(os.Stderr, say(`Mika relaie : prête ce réseau au serveur de Mika (SSH, ping, scan).

  mika-relaie [adresse de Mika] [clé]   se brancher (l'adresse et la clé sont gardées pour la fois suivante)
  mika-relaie oublier                   effacer l'adresse et la clé gardées

Options :
`, `Mika relaie: lends this network to Mika's server (SSH, ping, scan).

  mika-relaie [Mika's address] [key]    connect (the address and the key are kept for next time)
  mika-relaie oublier                   erase the kept address and key

Options:
`))
	flag.PrintDefaults()
}

func main() {
	path, err := configPath()
	if err != nil {
		path = besideName
	}
	file := flag.String("config", path, say("le fichier où sont gardées l'adresse et la clé",
		"the file that keeps the address and the key"))
	quiet := flag.Bool("silence", false, say("n'écrire que les branchements et les erreurs",
		"only write connections and errors"))
	shown := flag.Bool("version", false, say("dire la version", "print the version"))
	flag.Usage = usage
	flag.Parse()
	if *shown {
		fmt.Println("mika-relaie", version)
		return
	}
	if flag.Arg(0) == "oublier" {
		if err := os.Remove(*file); err != nil && !errors.Is(err, os.ErrNotExist) {
			fail(exitConfig, err.Error())
		}
		fmt.Println(say("Adresse et clé effacées de cette machine.", "Address and key erased from this machine."))
		return
	}
	c, asked := settle(flag.Args(), *file)
	target, err := endpoint(c.Server)
	if err != nil {
		fail(exitConfig, err.Error())
	}
	if !strings.HasPrefix(c.Key, "mkr_") {
		fail(exitConfig, say("La clé d'un relais commence par « mkr_ ».", "A relay key starts with “mkr_”."))
	}
	if c.Name != "" {
		note(fmt.Sprintf(say("Relais « %s », pour %s.", "Relay “%s”, for %s."), c.Name, c.Owner))
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	leave(serve(ctx, target, c, *quiet, func() {
		if asked {
			asked = false
			if err := writeConfig(*file, c); err != nil {
				note(say("Adresse et clé pas gardées : ", "Address and key not kept: ") + err.Error())
			}
		}
	}))
}

// serve reste branché : une coupure se retente, de plus en plus tard ; une clé refusée ou servie ailleurs arrête tout.
func serve(ctx context.Context, target string, c config, quiet bool, welcomed func()) int {
	wait := time.Second
	for {
		began := time.Now()
		err := connect(ctx, target, c.Key, quiet, welcomed)
		if ctx.Err() != nil {
			note(say("Débranché.", "Disconnected."))
			return 0
		}
		var final *finalError
		if errors.As(err, &final) {
			note(final.Error())
			return final.code
		}
		if time.Since(began) > time.Minute {
			wait = time.Second
		}
		pause := wait + time.Duration(rand.Int64N(int64(wait)/2+1))
		note(fmt.Sprintf(say("Pas branché (%v). Nouvel essai dans %d s.", "Not connected (%v). Retrying in %d s."), err,
			int(pause.Seconds()+0.5)))
		select {
		case <-ctx.Done():
			return 0
		case <-time.After(pause):
		}
		wait = min(wait*2, time.Minute)
	}
}

func note(text string) {
	fmt.Println(time.Now().Format("15:04:05"), clean(text, 500))
}

func fail(code int, text string) {
	fmt.Fprintln(os.Stderr, text)
	leave(code)
}

// leave finit. Une fenêtre ouverte par un double-clic se fermerait avec le programme, et ce qu'il vient de dire avec
// elle : sur un arrêt qu'il n'a pas choisi, il attend une touche.
func leave(code int) {
	if code != 0 && ownWindow() {
		ask(bufio.NewReader(os.Stdin), say("Appuie sur Entrée pour fermer. ", "Press Enter to close. "))
	}
	os.Exit(code)
}
