# Regular packages (rather than bare directories) so that the mirrored test
# subpackages - core/, evaluators/, metrics/, models/, agents/ - are imported as
# `framework_tests.<name>` and never shadow the top-level source packages of the
# same name on sys.path.
