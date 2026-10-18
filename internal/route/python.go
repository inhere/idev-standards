package route

// PythonEnv names an explicit interpreter override.
const PythonEnv = "IDEV_STD_PYTHON"

// FindPython returns the interpreter command (program plus fixed leading
// arguments) in the design's discovery order: IDEV_STD_PYTHON, python3,
// python, and on Windows the `py -3` launcher.
func FindPython(getenv func(string) string, lookPath func(string) (string, error), goos string, config map[string]string) ([]string, error) {
	explicit := getenv(PythonEnv)
	if explicit == "" {
		explicit = config["python"]
	}
	if explicit != "" {
		if _, err := lookPath(explicit); err != nil {
			return nil, newError(CodePythonNotFound, "%s=%q is not executable: %v", PythonEnv, explicit, err)
		}
		return []string{explicit}, nil
	}
	candidates := [][]string{{"python3"}, {"python"}}
	if goos == "windows" {
		candidates = append(candidates, []string{"py", "-3"})
	}
	for _, c := range candidates {
		if _, err := lookPath(c[0]); err == nil {
			return c, nil
		}
	}
	return nil, newError(CodePythonNotFound, "no python3, python%s found on PATH; set %s", windowsHint(goos), PythonEnv)
}

func windowsHint(goos string) string {
	if goos == "windows" {
		return " or py -3"
	}
	return ""
}
