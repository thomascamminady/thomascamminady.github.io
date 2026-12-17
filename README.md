# camminady.dev

## Updating the CV

The front matter and contact details at the top of `docs/cv.md` are maintained
here. Everything below the generated marker is refreshed by running
`make base` in the sibling CV checkout. Review the diff before pushing to
`main`. MkDocs builds the public PDF from the same page. Deployments use the
committed Markdown and require no access to the private CV checkout.
